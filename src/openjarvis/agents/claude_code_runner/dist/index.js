import { query } from "@anthropic-ai/claude-agent-sdk";
const OUTPUT_START = "---OPENJARVIS_OUTPUT_START---";
const OUTPUT_END = "---OPENJARVIS_OUTPUT_END---";
function emitResult(response) {
  console.log(OUTPUT_START);
  console.log(JSON.stringify(response));
  console.log(OUTPUT_END);
}
function emitError(message) {
  emitResult({
    content: message,
    tool_results: [],
    metadata: { error: true }
  });
}
async function readStdin() {
  return new Promise((resolve, reject) => {
    let data = "";
    process.stdin.setEncoding("utf-8");
    process.stdin.on("data", (chunk) => {
      data += chunk;
    });
    process.stdin.on("end", () => resolve(data));
    process.stdin.on("error", (err) => reject(err));
  });
}
async function main() {
  let request;
  try {
    const raw = await readStdin();
    request = JSON.parse(raw);
  } catch (err) {
    emitError(`Failed to parse input: ${err}`);
    process.exit(1);
    return;
  }
  if (request.api_key) {
    process.env.ANTHROPIC_API_KEY = request.api_key;
  }
  try {
    const options = { maxTurns: 30 };
    if (request.workspace) options.cwd = request.workspace;
    if (request.system_prompt) options.systemPrompt = request.system_prompt;
    if (request.allowed_tools?.length) options.allowedTools = request.allowed_tools;
    if (request.session_id) options.resume = request.session_id;
    const response = query({ prompt: request.prompt, options });
    let content = "";
    let messageCount = 0;
    let sessionId = request.session_id;
    let usage;
    let costUsd;
    const toolResults = [];
    const pendingByToolId = /* @__PURE__ */ new Map();
    for await (const msg of response) {
      messageCount += 1;
      if (msg.session_id) sessionId = msg.session_id;
      if (msg.type === "assistant") {
        for (const block of msg.message?.content ?? []) {
          if (block.type === "text" && block.text) {
            content = content ? `${content}
${block.text}` : block.text;
          } else if (block.type === "tool_use") {
            const entry = {
              tool_name: block.name,
              content: JSON.stringify(block.input ?? {}),
              success: true
            };
            toolResults.push(entry);
            if (block.id) pendingByToolId.set(block.id, entry);
          }
        }
      } else if (msg.type === "user") {
        for (const block of msg.message?.content ?? []) {
          if (block.type !== "tool_result") continue;
          const entry = pendingByToolId.get(block.tool_use_id);
          if (!entry) continue;
          entry.content = typeof block.content === "string" ? block.content : JSON.stringify(block.content);
          entry.success = !block.is_error;
        }
      } else if (msg.type === "result") {
        if (typeof msg.result === "string" && msg.result) content = msg.result;
        usage = msg.usage;
        costUsd = msg.total_cost_usd;
        if (msg.is_error) {
          emitError(`Claude Code run failed: ${msg.result ?? msg.subtype}`);
          process.exit(1);
          return;
        }
      }
    }
    emitResult({
      content,
      tool_results: toolResults,
      metadata: {
        message_count: messageCount,
        session_id: sessionId || void 0,
        usage,
        total_cost_usd: costUsd
      }
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    emitError(`Claude Code SDK error: ${message}`);
    process.exit(1);
  }
}
main();
