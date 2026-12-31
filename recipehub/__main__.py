"""CLI:
  python -m recipehub serve            run web app + background converter
  python -m recipehub scan [--folder F]       convert pending notes once and exit (F: one top-level folder)
  python -m recipehub reindex                 rebuild the SQLite recipe index from the vault
  python -m recipehub empty [--folder F] [--delete]   list (or delete) empty notes: no text, only spaces or zero bytes
  python -m recipehub convert FILE.md  print the converted Markdown (no files changed)
  python -m recipehub ask "REQUEST"    preview a generated recipe in the terminal
  python -m recipehub evaluate ...    check local drafts on a fixed set of requests
  python -m recipehub nutrition ...    per-ingredient nutrition facts (see: nutrition --help)
  python -m recipehub translate [--to ru] [--backend ollama|claude|codex|agy] [--model M] [--batch 5] [--workers 1] [--limit N] [--force]
"""
import sys


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "serve":
        from .server import main as serve
        serve()
    elif cmd == "scan":
        import logging
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        from .vault import scan_once
        from .config import CFG
        CFG.settle_seconds = 0
        folder = sys.argv[sys.argv.index("--folder") + 1] if "--folder" in sys.argv else None
        if folder and not (CFG.recipes_dir / folder).is_dir():
            sys.exit(f"no folder {folder!r} in {CFG.recipes_dir}")
        print(f"{scan_once(folder)} note(s) processed")
    elif cmd == "reindex":
        import time
        from . import index
        t0 = time.perf_counter()
        stats = index.rebuild()
        dt = time.perf_counter() - t0
        print(f"Indexed {stats['total']} note(s) ({stats['added_or_updated']} parsed) in {dt:.2f}s -> {index.db_path()}")
    elif cmd == "empty":
        from .config import CFG
        folder = sys.argv[sys.argv.index("--folder") + 1] if "--folder" in sys.argv else None
        root = CFG.recipes_dir / folder if folder else CFG.recipes_dir
        for p in sorted(root.rglob("*.md")):
            if any(x.startswith(".") for x in p.relative_to(CFG.recipes_dir).parts):
                continue
            if not p.read_bytes().replace(b"\0", b"").strip():
                if "--delete" in sys.argv:
                    p.unlink()
                print(("deleted " if "--delete" in sys.argv else "") + str(p.relative_to(CFG.recipes_dir)))
    elif cmd == "validate":
        from .validate import main as validate
        sys.exit(validate(sys.argv[2:]))
    elif cmd == "nutrition":
        from .nutrition import main as nutrition
        sys.exit(nutrition(sys.argv[2:]))
    elif cmd == "translate":
        sys.exit(run_translate(sys.argv[2:]))
    elif cmd == "evaluate":
        from .evaluation import main as evaluate
        sys.exit(evaluate(sys.argv[2:]))
    elif cmd == "ask" and len(sys.argv) > 2:
        from . import settings
        from .generator import ask
        from .llm import LLMError
        from .markdown_io import render

        message = " ".join(sys.argv[2:]).strip()
        if not message or len(message) > 4000:
            sys.exit("Enter a recipe request of 1–4000 characters.")
        route = settings.routing()
        print(f"Drafting with {settings.name_label(route.drafts, route.model_for(route.drafts))}…", file=sys.stderr, flush=True)
        try:
            recipe, reviewer = ask(message, lambda stage, model: print(
                f"Reviewing with {model}…" if stage == "reviewing" else "Looking up nutrition…",
                file=sys.stderr, flush=True,
            ), route)
        except LLMError as error:
            sys.exit(str(error))
        if reviewer:
            print(f"Reviewed by {reviewer}.", file=sys.stderr)
        print(render(recipe))
    elif cmd == "convert" and len(sys.argv) > 2:
        from pathlib import Path
        from .markdown_io import render
        from .pipeline import convert_text
        p = Path(sys.argv[2])
        r = convert_text(p.read_text(encoding="utf-8"), p.stem)
        print(render(r) if r else "Not a recipe.")
    else:
        print(__doc__)


def run_translate(argv: list[str] | None = None) -> int:
    import argparse
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from . import index, settings, translations

    parser = argparse.ArgumentParser(prog="python -m recipehub translate")
    parser.add_argument("--to", default="ru", help="Target language code (default: ru)")
    parser.add_argument("--backend", default=None, choices=["ollama", "claude", "codex", "agy"], help="LLM backend")
    parser.add_argument("--model", default=None, help="LLM model override")
    parser.add_argument("--batch", type=int, default=5, help="Recipes per batch (min 1)")
    parser.add_argument("--workers", type=int, default=1, help="Parallel worker threads (min 1)")
    parser.add_argument("--limit", type=int, default=None, help="Max recipes to translate")
    parser.add_argument("--force", action="store_true", help="Re-translate even if source_hash matches")
    args = parser.parse_args(argv)

    batch_size = max(1, args.batch)
    workers = max(1, args.workers)
    target_lang = args.to
    route = settings.routing()  # an explicit --backend wins over saved settings and .env
    backend = args.backend
    model = args.model

    t0 = time.perf_counter()
    recipes, _ = index.list_all_recipes(sync_first=True)
    paths = [r.path for r in recipes]
    total_all = len(recipes)
    hashes = {p: translations.source_hash(r) for r, p in zip(recipes, paths)}
    existing = translations.get_translations_map(paths, target_lang, hashes)

    pending: list[tuple[object, str, str]] = []
    skipped = 0
    for r, p in zip(recipes, paths):
        status = existing.get(p, ("missing", None))[0]
        if not args.force and status == "ok":
            skipped += 1
            continue
        pending.append((r, p, hashes[p]))

    if args.limit is not None:
        pending = pending[: max(0, args.limit)]

    total_todo = len(pending)
    if total_todo == 0:
        dt = time.perf_counter() - t0
        print(f"Nothing to translate (0/{total_all} pending, {skipped} skipped) in {dt:.2f}s.")
        return 0

    batches = [pending[i : i + batch_size] for i in range(0, total_todo, batch_size)]
    translated = 0
    failed = 0
    done_count = 0

    def _process_chunk(chunk):
        chunk_recipes = [item[0] for item in chunk]
        chunk_results = translations.translate_batch(
            chunk_recipes,
            target_lang,
            backend=backend,
            model=model,
            batch_size=len(chunk_recipes),
            route=route,
        )
        saved = []
        for (r, p, h), (_, data) in zip(chunk, chunk_results):
            translations.save_translation(p, target_lang, h, data)
            saved.append(r.title)
        return saved

    try:
        if workers == 1:
            for chunk in batches:
                try:
                    titles = _process_chunk(chunk)
                    for title in titles:
                        done_count += 1
                        translated += 1
                        print(f"[{done_count}/{total_todo}] Translated \"{title}\"")
                except Exception as e:
                    for r, _, _ in chunk:
                        done_count += 1
                        failed += 1
                        print(f"[{done_count}/{total_todo}] Failed \"{r.title}\": {e}", file=sys.stderr)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(_process_chunk, chunk): chunk for chunk in batches}
                for fut in as_completed(futures):
                    chunk = futures[fut]
                    try:
                        titles = fut.result()
                        for title in titles:
                            done_count += 1
                            translated += 1
                            print(f"[{done_count}/{total_todo}] Translated \"{title}\"")
                    except Exception as e:
                        for r, _, _ in chunk:
                            done_count += 1
                            failed += 1
                            print(f"[{done_count}/{total_todo}] Failed \"{r.title}\": {e}", file=sys.stderr)
    except KeyboardInterrupt:
        dt = time.perf_counter() - t0
        print(
            f"\nInterrupted after {dt:.2f}s: {translated} translated, {skipped} skipped, {failed} failed "
            f"(total vault: {total_all}).",
            file=sys.stderr,
        )
        return 130

    dt = time.perf_counter() - t0
    print(
        f"Done in {dt:.2f}s: {translated} translated, {skipped} skipped, {failed} failed "
        f"(total vault: {total_all})."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    main()
