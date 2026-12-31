"""Pipeline: translate text, process files and folders."""
import codecs
import os
import shutil

from .config import load_detectors, load_settings, rule_enabled
from .context import Context, Finding
from .detectors import compile_detectors, run_detectors
from .masking import mask, unmask
from .rules import FINAL_RULES, RULES

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


class Translator(object):
    def __init__(self, settings=None, detectors=None):
        self.settings = settings or load_settings()
        dets = load_detectors() if detectors is None else detectors
        self.compiled = compile_detectors(dets, self.settings)

    def translate_text(self, text):
        """Return (new_text, findings). Original text is returned on a safety failure."""
        eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
        masked, segs = mask(text)
        ctx = Context(masked, segs, self.settings, eol)
        before_depth = masked.count("(") - masked.count(")")
        for rid, fn in RULES:
            if rule_enabled(self.settings, rid):
                fn(ctx)
        if rule_enabled(self.settings, "detectors"):
            run_detectors(ctx, self.compiled)
        for rid, fn in FINAL_RULES:
            if rule_enabled(self.settings, rid):
                fn(ctx)
        after_depth = ctx.text.count("(") - ctx.text.count(")")
        if after_depth != before_depth:
            raise ValueError("safety check failed: parenthesis balance changed")
        return unmask(ctx.text, ctx.segments), ctx.findings


# ------------------------------------------------------------ file IO
def decode_bytes(data):
    """Return (text, encoding, bom_bytes)."""
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8"), "utf-8", codecs.BOM_UTF8
    if data.startswith(codecs.BOM_UTF16_LE):
        return data[2:].decode("utf-16-le"), "utf-16-le", codecs.BOM_UTF16_LE
    if data.startswith(codecs.BOM_UTF16_BE):
        return data[2:].decode("utf-16-be"), "utf-16-be", codecs.BOM_UTF16_BE
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        return data.decode("cp1252"), "cp1252", b""


def encode_text(text, encoding, bom):
    return bom + text.encode(encoding)


def discover(src, only=None):
    """Yield (relative_path) of every file under src, skipping VCS/cache dirs."""
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        rel_root = os.path.relpath(root, src)
        if only and rel_root == ".":
            dirs[:] = [d for d in dirs if d == only]
            continue
        for f in sorted(files):
            yield os.path.normpath(os.path.join(rel_root, f))


def run(src, out=None, in_place=False, translator=None, only=None, copy_other=True):
    """Translate every .sql under src. Returns (findings_rows, stats).

    findings_rows: list of dicts with file + Finding fields.
    """
    translator = translator or Translator()
    rows = []
    stats = {"sql_files": 0, "changed": 0, "errors": 0, "copied": 0, "changed_files": []}
    src = os.path.abspath(src)
    if out:
        out = os.path.abspath(out)
        if out == src or out.startswith(src + os.sep):
            raise ValueError("--out must not be inside --src")

    for rel in discover(src, only):
        src_path = os.path.join(src, rel)
        is_sql = rel.lower().endswith(".sql")
        dest = os.path.join(out, rel) if out else None
        if not is_sql:
            if dest and copy_other:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src_path, dest)
                stats["copied"] += 1
            continue

        stats["sql_files"] += 1
        with open(src_path, "rb") as f:
            data = f.read()
        new_data = data
        try:
            text, enc, bom = decode_bytes(data)
            new_text, findings = translator.translate_text(text)
            new_data = encode_text(new_text, enc, bom)
        except Exception as exc:  # keep the run going; original file stays untouched
            stats["errors"] += 1
            findings = [Finding("ERR", "manual", "error", 0, "File not translated: %s" % exc, "")]
            new_data = data
        for fd in findings:
            row = fd._asdict()
            row["file"] = rel.replace(os.sep, "/")
            rows.append(row)
        changed = new_data != data
        if changed:
            stats["changed"] += 1
            stats["changed_files"].append(rel.replace(os.sep, "/"))
        if dest:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as f:
                f.write(new_data)
        elif in_place and changed:
            with open(src_path, "wb") as f:
                f.write(new_data)
    return rows, stats
