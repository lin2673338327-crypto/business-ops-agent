#!/usr/bin/env node
/**
 * Pi SDK 执行器：从 stdin 读取 JSON 参数，创建真实 Pi Agent 会话运行 weekly-ops-report，
 * 把所有事件以 JSONL 逐行写到 stdout，供 Python 侧解析成 SSE。
 *
 * 输入 JSON:
 *   { prompt, skillName, skillDir, cwd, jobId }
 *
 * 由 backend/services/pi_agent_bridge.py 启动，一般不用手动跑。
 */

import {
	createAgentSession,
	DefaultResourceLoader,
	getAgentDir,
	ModelRegistry,
	ModelRuntime,
	SessionManager,
} from "@earendil-works/pi-coding-agent";

const emit = (obj) => {
	process.stdout.write(JSON.stringify(obj) + "\n");
};

const readStdin = async () => {
	const chunks = [];
	for await (const chunk of process.stdin) chunks.push(chunk);
	return Buffer.concat(chunks).toString("utf8");
};

const main = async () => {
	const raw = await readStdin();
	const params = JSON.parse(raw || "{}");
	const { prompt, skillName = "weekly-ops-report", skillDir, cwd = process.cwd(), jobId = "" } = params;

	emit({ type: "runner_start", jobId, cwd, skillDir, node: process.version });

	// 1) 凭证 + 模型注册表（1.7.0 中 AuthStorage 已由 ModelRuntime 承担）
	const modelRuntime = await ModelRuntime.create();
	const modelRegistry = new ModelRegistry(modelRuntime);

	// 2) 资源加载：显式挂载 skill 目录
	const resourceLoader = new DefaultResourceLoader({
		cwd,
		agentDir: getAgentDir(),
		additionalSkillPaths: [skillDir],
		noExtensions: true,
	});
	await resourceLoader.reload();

	const { skills, diagnostics } = resourceLoader.getSkills();
	const loaded = skills.map((s) => ({ name: s.name, filePath: s.filePath }));
	const target = skills.find((s) => s.name === skillName);
	emit({
		type: "skill_loaded",
		skillName,
		found: Boolean(target),
		skills: loaded,
		target: target ? { name: target.name, filePath: target.filePath } : null,
		diagnostics: diagnostics.map((d) => ({ type: d.type, message: d.message })),
	});
	if (!target) {
		emit({ type: "error", message: `Skill '${skillName}' 未被加载，已加载：${loaded.map((s) => s.name).join(", ")}` });
		process.exit(2);
	}

	// 3) 选模型：优先环境变量，否则取第一个可用模型
	let model;
	if (process.env.PI_MODEL_PROVIDER && process.env.PI_MODEL_ID) {
		model = modelRegistry.find(process.env.PI_MODEL_PROVIDER, process.env.PI_MODEL_ID);
	}
	if (!model) {
		const available = await modelRuntime.getAvailable();
		model = available[0];
	}
	if (!model) {
		emit({ type: "error", message: "没有可用模型，请先运行 `pi` 登录或配置 ~/.pi/agent/auth.json" });
		process.exit(3);
	}
	emit({ type: "model", provider: model.provider, id: model.id, name: model.name });

	// 4) 创建内存会话，避免污染历史
	const { session } = await createAgentSession({
		cwd,
		model,
		modelRuntime,
		resourceLoader,
		sessionManager: SessionManager.inMemory(),
		tools: params.readOnly ? ["read"] : ["read", "bash"],
	});

	try {
		// 5) 订阅事件流
		session.subscribe((event) => {
			if (event.type === "message_update") {
				const ev = event.assistantMessageEvent;
				if (ev?.type === "text_delta" && ev.delta) {
					emit({ type: "delta", text: ev.delta });
				}
				return;
			}
			if (event.type === "tool_execution_start") {
				emit({ type: "tool_start", tool: event.toolName, args: event.args });
				return;
			}
			if (event.type === "tool_execution_end") {
				emit({ type: "tool_end", tool: event.toolName, isError: event.isError });
				return;
			}
			emit({ type: "sdk_event", eventType: event.type });
		});

		emit({ type: "sdk_event", eventType: "session_ready" });
		await session.prompt(prompt);

		const finalText = session.getLastAssistantText() ?? "";
		emit({ type: "done", markdown: finalText, length: finalText.length });
	} catch (err) {
		emit({ type: "error", message: String(err?.stack || err) });
		process.exitCode = 1;
	} finally {
		session.dispose();
	}
};

main().catch((err) => {
	emit({ type: "error", message: String(err?.stack || err) });
	process.exit(1);
});
