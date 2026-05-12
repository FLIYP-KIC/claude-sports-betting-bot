/** Optional Langfuse tracing for short-lived Trigger.dev tasks. */

let tracerProvider: any;
let started = false;

function enabled(): boolean {
  return Boolean(process.env.LANGFUSE_PUBLIC_KEY && process.env.LANGFUSE_SECRET_KEY);
}

function langfuseBaseUrl(): string {
  return process.env.LANGFUSE_BASE_URL ?? process.env.LANGFUSE_HOST ?? "https://cloud.langfuse.com";
}

function exportedConstructor(moduleExports: any, exportName: string): any {
  const candidates = [
    moduleExports?.[exportName],
    moduleExports?.default?.[exportName],
    moduleExports?.[exportName]?.default,
    moduleExports?.default,
  ];
  const ctor = candidates.find((candidate) => typeof candidate === "function");
  if (!ctor) throw new TypeError(`${exportName} export is not a constructor`);
  return ctor;
}

async function ensureLangfuse(): Promise<boolean> {
  if (!enabled()) return false;
  process.env.LANGFUSE_BASE_URL = langfuseBaseUrl();
  if (started) return true;
  try {
    const [traceNode, otel, tracing] = await Promise.all([
      import("@opentelemetry/sdk-trace-node"),
      import("@langfuse/otel"),
      import("@langfuse/tracing"),
    ]);
    const NodeTracerProvider = exportedConstructor(traceNode, "NodeTracerProvider");
    const LangfuseSpanProcessor = exportedConstructor(otel, "LangfuseSpanProcessor");

    tracerProvider = new NodeTracerProvider({
      spanProcessors: [
        new LangfuseSpanProcessor({
          publicKey: process.env.LANGFUSE_PUBLIC_KEY,
          secretKey: process.env.LANGFUSE_SECRET_KEY,
          baseUrl: process.env.LANGFUSE_BASE_URL,
          exportMode: "immediate",
          environment: process.env.TRIGGER_ENV ?? process.env.NODE_ENV ?? "production",
        }),
      ],
    });
    tracing.setLangfuseTracerProvider(tracerProvider);
    started = true;
    return true;
  } catch (e) {
    console.error("[Langfuse] setup failed:", e);
    return false;
  }
}

function textOutput(response: any): string {
  try {
    return response.content?.[0]?.text ?? "";
  } catch {
    return "";
  }
}

export async function traceGeneration<T>(
  name: string,
  model: string,
  input: unknown,
  metadata: Record<string, unknown>,
  fn: () => Promise<T>,
): Promise<T> {
  const ready = await ensureLangfuse();
  if (!ready) return await fn();

  let generation: any;
  try {
    const { startObservation } = await import("@langfuse/tracing");
    generation = startObservation(name, { model, input, metadata }, { asType: "generation" });
  } catch (e) {
    console.error("[Langfuse] trace failed:", e);
    return await fn();
  }

  try {
    let result: T;
    try {
      result = await fn();
    } catch (e: any) {
      try {
        generation.update({ metadata: { ...metadata, error: e?.message ?? String(e) } });
      } catch {
        // Tracing must never mask the model error.
      }
      throw e;
    }
    try {
      generation.update({ output: textOutput(result) });
    } catch {
      // Keep tracing best-effort.
    }
    return result;
  } catch (e: any) {
    throw e;
  } finally {
    try {
      generation.end();
      await tracerProvider?.forceFlush?.();
    } catch {
      // Keep tracing best-effort.
    }
  }
}
