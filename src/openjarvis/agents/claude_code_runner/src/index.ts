/**
 * OpenJarvis Claude Code Runner
 *
 * Reads a JSON request from stdin, invokes the Claude Agent SDK,
 * and writes sentinel-wrapped JSON output to stdout.
 *
 * Input (JSON on stdin):
 *   { prompt, api_key, workspace, allowed_tools, system_prompt, session_id }
 *
 * Output (on stdout, between sentinels):
 *   ---OPENJARVIS_OUTPUT_START---
 *   { content, tool_results, metadata }
 *   ---OPENJARVIS_OUTPUT_END---
 *
 * Auth: `api_key` is optional. Left empty, this process inherits whatever
 * credentials Claude Code itself uses, so a subscription login works here and
 * no API key is required.
 */

import { query } from "@anthropic-ai/claude-agent-sdk";

const OUTPUT_START = "---OPENJARVIS_OUTPUT_START---";
const OUTPUT_END = "---OPENJARVIS_OUTPUT_END---";

interface RunnerRequest {
  prompt: string;
  api_key: string;
  workspace: string;
  allowed_tools: string[];
  system_prompt: string;
  session_id: string;
}

interface ToolResultEntry {
  tool_name: string;
  content: string;
  success: boolean;
}

interface RunnerResponse {
  content: string;
  tool_results: ToolResultEntry[];
  metadata: Record<string, unknown>;
}

function emitResult(response: RunnerResponse): void {
  console.log(OUTPUT_START);
  console.log(JSON.stringify(response));
  console.log(OUTPUT_END);
}

function emitError(message: string): void {
  emitResult({
    content: message,
    tool_results: [],
    metadata: { error: true },
  });
}

async function readStdin(): Promise<string> {
  return new Promise((resolve, reject) => {
    let data = "";
    process.stdin.setEncoding("utf-8");
    process.stdin.on("data", (chunk: string) => {
      data += chunk;
    });
    process.stdin.on("end", () => resolve(data));
    process.stdin.on("error", (err: Error) => reject(err));
  });
}

async function main(): Promise<void> {
  let request: RunnerRequest;

  try {
    const raw = await readStdin();
    request = JSON.parse(raw) as RunnerRequest;
  } catch (err) {
    emitError(`Failed to parse input: ${err}`);
    process.exit(1);
    return;
  }

  // Only set a key when one was supplied. Leaving it unset is what lets the SDK
  // fall back to Claude Code's own credentials (i.e. a subscription login).
  if (request.api_key) {
    process.env.ANTHROPIC_API_KEY = request.api_key;
  }

  try {
    const options: Record<string, unknown> = { maxTurns: 30 };
    if (request.workspace) options.cwd = request.workspace;
    if (request.system_prompt) options.systemPrompt = request.system_prompt;
    if (request.allowed_tools?.length) options.allowedTools = request.allowed_tools;
    if (request.session_id) options.resume = request.session_id;

    // query() returns an async iterable of SDKMessage — not an array.
    const response = query({ prompt: request.prompt, options: options as never });

    let content = "";
    let messageCount = 0;
    let sessionId = request.session_id;
    let usage: unknown;
    let costUsd: unknown;
    const toolResults: ToolResultEntry[] = [];
    // tool_use and its matching tool_result arrive as separate messages.
    const pendingByToolId = new Map<string, ToolResultEntry>();

    for await (const msg of response as AsyncIterable<Record<string, any>>) {
      messageCount += 1;
      if (msg.session_id) sessionId = msg.session_id;

      if (msg.type === "assistant") {
        for (const block of msg.message?.content ?? []) {
          if (block.type === "text" && block.text) {
            content = content ? `${content}\n${block.text}` : block.text;
          } else if (block.type === "tool_use") {
            const entry: ToolResultEntry = {
              tool_name: block.name,
              content: JSON.stringify(block.input ?? {}),
              success: true,
            };
            toolResults.push(entry);
            if (block.id) pendingByToolId.set(block.id, entry);
          }
        }
      } else if (msg.type === "user") {
        // Tool results come back on the user turn. Match by tool_use_id rather
        // than assuming the most recent call, which breaks on parallel tools.
        for (const block of msg.message?.content ?? []) {
          if (block.type !== "tool_result") continue;
          const entry = pendingByToolId.get(block.tool_use_id);
          if (!entry) continue;
          entry.content =
            typeof block.content === "string"
              ? block.content
              : JSON.stringify(block.content);
          entry.success = !block.is_error;
        }
      } else if (msg.type === "result") {
        // Terminal message: carries the final answer and run accounting.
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
        session_id: sessionId || undefined,
        usage,
        total_cost_usd: costUsd,
      },
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    emitError(`Claude Code SDK error: ${message}`);
    process.exit(1);
  }
}

main();
