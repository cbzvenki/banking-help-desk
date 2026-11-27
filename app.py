"""Banking Help Desk - start with:  python app.py   (then open http://127.0.0.1:8765/)

Options:  --port 8766   --host 0.0.0.0 (Docker)   --no-browser   --pdf-dir "path/to/pdfs"
Configuration is read from environment variables or a .env file (see .env.example).
"""
import argparse
import os
from pathlib import Path
from threading import Timer
import webbrowser


def main():
    parser = argparse.ArgumentParser(description="Banking Help Desk")
    parser.add_argument("--pdf-dir", type=Path, default=None)
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", 8765)))
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.pdf_dir:
        os.environ["BANKING_PDF_DIR"] = str(args.pdf_dir)
    # Keep LangChain/LangSmith global tracing keys from leaking into this app: we trace with OpenTelemetry.
    for setting in ("LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING", "LANGSMITH_TRACING_V2"):
        os.environ[setting] = "false"

    import uvicorn

    from helpdesk import services
    from helpdesk.server import create_app

    svc = services()
    app = create_app()
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"Banking Help Desk running at {url}  ({len(svc.corpus.guides)} guides, {svc.settings.mode_label}, "
          f"embeddings: {svc.retriever.embedder.name})", flush=True)
    if not args.no_browser:
        Timer(1.0, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
