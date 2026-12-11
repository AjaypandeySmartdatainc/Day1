// Forwards /api/* to the Python FastAPI backend, so the browser never talks to it directly.
const BACKEND = process.env.BACKEND_URL ?? "http://127.0.0.1:8010";

async function proxy(req: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  try {
    const res = await fetch(`${BACKEND}/${path.map(encodeURIComponent).join("/")}`, {
      method: req.method,
      headers: { "content-type": "application/json" },
      body: req.method === "POST" ? await req.text() : undefined,
      cache: "no-store",
    });
    return new Response(res.body, {
      status: res.status,
      headers: { "content-type": res.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ detail: "The agent backend is not running. Start it with run.bat." }, { status: 503 });
  }
}

export { proxy as GET, proxy as POST };
