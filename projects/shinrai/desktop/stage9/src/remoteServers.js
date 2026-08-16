/**
 * Spark remote MCP plane — GPU OS §9 / Desktop §14 three-plane model.
 *
 * Remote tools receive ONLY explicit payloads the broker chose to send.
 * They never see workspace paths, credentials, or catalog handles.
 *
 * Mapping to GPU OS §9.1 names:
 *   mcp-embed → spark-embed
 *   mcp-rerank → spark-rerank
 *   mcp-doc-parse → spark-doc-parse  (PRODUCT Unlimited-OCR — NOT Spark /v1/ocr)
 *   mcp-vision → spark-vision
 *   mcp-transcribe → spark-transcribe
 *   mcp-cad → spark-cad
 *   mcp-websearch → spark-websearch
 */
export const REMOTE_SERVER_IDS = [
  "spark-embed",
  "spark-rerank",
  "spark-doc-parse",
  "spark-vision",
  "spark-transcribe",
  "spark-cad",
  "spark-websearch",
];

function tool(name, description, handler) {
  return { name, description, handler };
}

function assertNoPaths(args) {
  const blob = JSON.stringify(args || {});
  if (/[A-Za-z]:\\|\/home\/|\/Users\/|\\\\/.test(blob)) {
    const err = new Error("remote_mcp_payload_must_not_contain_paths");
    err.code = "mcp.remote_path_forbidden";
    throw err;
  }
}

function remoteServer(id, tools, invokeAsync) {
  const s = {
    id,
    plane: "remote",
    enabled: true,
    protocol: "1.0",
    tools,
    invokeAsync,
  };
  s.invoke = (toolName, args) => {
    const t = s.tools.find((x) => x.name === toolName);
    if (!t) throw new Error(`no tool ${toolName}`);
    return t.handler(args || {});
  };
  s.toolCatalog = () => s.tools.map(({ name, description }) => ({ name, description }));
  return s;
}

/**
 * @param {{ sparkBaseUrl?: string, productOcrUrl?: string, asrUrl?: string, fetchImpl?: typeof fetch, mock?: boolean }} opts
 */
export function createSparkRemoteServers(opts = {}) {
  const base = (opts.sparkBaseUrl || process.env.SHINRAI_SPARK_URL || "").replace(/\/$/, "");
  const productOcr = (
    opts.productOcrUrl ||
    process.env.SIL_PRODUCT_OCR_URL ||
    ""
  ).replace(/\/$/, "");
  const asrBase = (opts.asrUrl || process.env.SHINRAI_ASR_URL || "").replace(/\/$/, "");
  const fetchImpl = opts.fetchImpl || globalThis.fetch;
  const mock = opts.mock === true || (!base && !productOcr && !asrBase && opts.mock !== false);

  async function sparkPost(path, body) {
    if (mock || !base) {
      if (path === "/v1/embed") {
        return { embeddings: [[0.1, 0.2, 0.3, 0.4]], dimensions: 4, model: "embed" };
      }
      if (path === "/v1/rerank") {
        return {
          results: [{ index: 0, score: 0.9 }, { index: 1, score: 0.1 }],
          model: "rerank",
        };
      }
      if (path === "/v1/generate") {
        return { text: "mock-vision-caption", model: "genius", finish_reason: "stop" };
      }
      return {};
    }
    if (!fetchImpl) throw new Error("fetch unavailable for remote MCP");
    const res = await fetchImpl(`${base}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`spark_http_${res.status}:${text.slice(0, 200)}`);
    }
    return res.json();
  }

  async function productOcrPost(body) {
    if (mock || !productOcr) {
      return {
        markdown: "# mock extract\nok",
        regions: [{ page: 1, bbox: [0, 0, 10, 10], text: "ok" }],
        not_spark_ocr: true,
        backend: "unlimited-ocr-mock",
      };
    }
    if (!fetchImpl) throw new Error("fetch unavailable for product OCR");
    // Unlimited-OCR speaks multipart `file` (same as Core ingest / SIL product_ocr).
    // Never POST Spark /v1/ocr — product OCR ≠ architectural Spark OCR (P5-C4).
    if (productOcr.includes("/v1/ocr") && !productOcr.includes("parse")) {
      throw new Error("product_ocr_url_must_not_be_spark_v1_ocr");
    }
    const raw =
      typeof body?.bytes_b64 === "string"
        ? Buffer.from(body.bytes_b64, "base64")
        : Buffer.isBuffer(body?.file_bytes)
          ? body.file_bytes
          : null;
    if (!raw || !raw.length) {
      throw new Error("product_ocr_missing_bytes");
    }
    const filename = String(body?.filename || "upload.bin").replace(/[/\\]/g, "_");
    const boundary = `----shinraimcp${Date.now().toString(16)}`;
    const header =
      `--${boundary}\r\n` +
      `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
      `Content-Type: application/octet-stream\r\n\r\n`;
    const footer = `\r\n--${boundary}--\r\n`;
    const payload = Buffer.concat([
      Buffer.from(header, "utf8"),
      raw,
      Buffer.from(footer, "utf8"),
    ]);
    const res = await fetchImpl(productOcr, {
      method: "POST",
      headers: {
        "Content-Type": `multipart/form-data; boundary=${boundary}`,
        Accept: "application/json",
      },
      body: payload,
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`product_ocr_http_${res.status}:${text.slice(0, 200)}`);
    }
    const json = await res.json();
    const markdown = String(json.markdown || json.text || "");
    return {
      ...json,
      markdown,
      text: markdown,
      not_spark_ocr: true,
      backend: "unlimited-ocr",
    };
  }

  async function asrPost(body) {
    if (mock || !asrBase) {
      return {
        transcript: "mock transcript",
        segments: [{ start: 0, end: 1, text: "mock transcript", speaker: "S1" }],
        backend: "asr-mock",
      };
    }
    if (!fetchImpl) throw new Error("fetch unavailable for ASR");
    const res = await fetchImpl(`${asrBase}/v1/transcribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`asr_http_${res.status}:${text.slice(0, 200)}`);
    }
    return res.json();
  }

  const servers = {
    "spark-embed": remoteServer(
      "spark-embed",
      [
        tool("embed_text", "Embed an explicit text payload via Spark alias embed (no paths)", (args) => {
          assertNoPaths(args);
          const input = String(args?.text ?? args?.input ?? "");
          if (!input) throw new Error("missing_text");
          if (mock || !base) {
            return { embeddings: [[0.1, 0.2, 0.3, 0.4]], dimensions: 4, model: "embed" };
          }
          throw new Error("use_invokeAsync_for_live_spark_embed");
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "embed_text") throw new Error(`no tool ${toolName}`);
        const input = String(args?.text ?? args?.input ?? "");
        if (!input) throw new Error("missing_text");
        return sparkPost("/v1/embed", {
          model: "embed",
          input,
          workload_class: "interactive",
        });
      }
    ),

    "spark-rerank": remoteServer(
      "spark-rerank",
      [
        tool("rerank_passages", "Rerank explicit passages via Spark alias rerank (no paths)", (args) => {
          assertNoPaths(args);
          const query = String(args?.query ?? "");
          const passages = args?.passages;
          if (!query || !Array.isArray(passages) || !passages.length) {
            throw new Error("missing_query_or_passages");
          }
          if (mock || !base) {
            return {
              results: passages.map((_, i) => ({ index: i, score: 1 / (i + 1) })),
              model: "rerank",
            };
          }
          throw new Error("use_invokeAsync_for_live_spark_rerank");
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "rerank_passages") throw new Error(`no tool ${toolName}`);
        const query = String(args?.query ?? "");
        const passages = args?.passages;
        if (!query || !Array.isArray(passages) || !passages.length) {
          throw new Error("missing_query_or_passages");
        }
        return sparkPost("/v1/rerank", {
          model: "rerank",
          query,
          passages,
          workload_class: "interactive",
        });
      }
    ),

    "spark-doc-parse": remoteServer(
      "spark-doc-parse",
      [
        tool(
          "parse_document_bytes",
          "Product Unlimited-OCR parse of explicit bytes/base64 (NOT Spark /v1/ocr)",
          (args) => {
            assertNoPaths(args);
            const hasPayload = args?.bytes_b64 || args?.markdown_hint || args?.text;
            if (!hasPayload) throw new Error("missing_document_payload");
            if (mock || !productOcr) {
              return {
                markdown: "# mock extract\nok",
                regions: [{ page: 1, bbox: [0, 0, 10, 10], text: "ok" }],
                not_spark_ocr: true,
                backend: "unlimited-ocr-mock",
              };
            }
            throw new Error("use_invokeAsync_for_live_product_ocr");
          }
        ),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "parse_document_bytes") throw new Error(`no tool ${toolName}`);
        return productOcrPost({
          bytes_b64: args?.bytes_b64,
          filename: args?.filename || "doc.bin",
          hints: args?.hints || {},
        });
      }
    ),

    "spark-vision": remoteServer(
      "spark-vision",
      [
        tool("caption_image", "Vision caption via Spark genius (explicit image_b64 payload)", (args) => {
          assertNoPaths(args);
          if (!args?.image_b64 && !args?.prompt) throw new Error("missing_image_or_prompt");
          if (mock || !base) {
            return { text: "mock-vision-caption", model: "genius", not_local_vlm: true };
          }
          throw new Error("use_invokeAsync_for_live_spark_vision");
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "caption_image") throw new Error(`no tool ${toolName}`);
        return sparkPost("/v1/generate", {
          model: "genius",
          messages: [
            {
              role: "user",
              content: [
                { type: "text", text: String(args?.prompt || "Describe this image.") },
                ...(args?.image_b64
                  ? [{ type: "image_url", image_url: { url: `data:image/png;base64,${args.image_b64}` } }]
                  : []),
              ],
            },
          ],
          workload_class: "interactive",
        });
      }
    ),

    "spark-transcribe": remoteServer(
      "spark-transcribe",
      [
        tool("transcribe_audio", "ASR of explicit audio_b64 payload (server ASR, not local)", (args) => {
          assertNoPaths(args);
          if (!args?.audio_b64 && !args?.text_stub) throw new Error("missing_audio_payload");
          if (mock || !asrBase) {
            return {
              transcript: "mock transcript",
              segments: [{ start: 0, end: 1, text: "mock transcript", speaker: "S1" }],
              backend: "asr-mock",
            };
          }
          throw new Error("use_invokeAsync_for_live_asr");
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "transcribe_audio") throw new Error(`no tool ${toolName}`);
        return asrPost({
          audio_b64: args?.audio_b64,
          language: args?.language || "auto",
        });
      }
    ),

    "spark-cad": remoteServer(
      "spark-cad",
      [
        tool("emit_concept", "Stateless CAD emit from explicit IR payload (concept_only)", (args) => {
          assertNoPaths(args);
          if (!args?.ir && !args?.sketch_hint) throw new Error("missing_ir");
          return { concept_only: true, status: "mock", backend: "cad-mock" };
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "emit_concept") throw new Error(`no tool ${toolName}`);
        return { concept_only: true, status: "accepted", ir: args?.ir || null };
      }
    ),

    "spark-websearch": remoteServer(
      "spark-websearch",
      [
        tool("web_search", "Egress-isolated search of an explicit query string (no paths)", (args) => {
          assertNoPaths(args);
          const q = String(args?.query ?? "");
          if (!q) throw new Error("missing_query");
          return {
            results: [{ title: "mock", url: "https://example.invalid", snippet: "untrusted" }],
            trust: "UNTRUSTED",
            backend: "websearch-mock",
          };
        }),
      ],
      async (toolName, args) => {
        assertNoPaths(args);
        if (toolName !== "web_search") throw new Error(`no tool ${toolName}`);
        const q = String(args?.query ?? "");
        if (!q) throw new Error("missing_query");
        // Live SearXNG wiring is env-gated elsewhere; hermetic path stays mock.
        if (mock || !process.env.SHINRAI_SEARXNG_URL) {
          return {
            results: [{ title: "mock", url: "https://example.invalid", snippet: "untrusted" }],
            trust: "UNTRUSTED",
            backend: "websearch-mock",
          };
        }
        const searx = String(process.env.SHINRAI_SEARXNG_URL).replace(/\/$/, "");
        const res = await fetchImpl(`${searx}/search?q=${encodeURIComponent(q)}&format=json`);
        if (!res.ok) throw new Error(`searx_http_${res.status}`);
        return { ...(await res.json()), trust: "UNTRUSTED", backend: "searxng" };
      }
    ),
  };

  return {
    servers,
    remote: true,
    mock,
    baseUrl: base || null,
    productOcrUrl: productOcr || null,
    asrUrl: asrBase || null,
  };
}
