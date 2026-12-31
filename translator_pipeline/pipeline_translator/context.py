"""Per-pipeline translation context and findings."""
from collections import namedtuple

from .config import is_set
from .connections import resolve_linked_service, resolve_sql_pool

Finding = namedtuple("Finding", "pipeline activity rule_id severity status message")

AUTO_IR = {None, "AutoResolveIntegrationRuntime"}


class TranslationError(Exception):
    """Raised when options.unmapped_action is 'fail'."""


class PipelineContext(object):
    def __init__(self, name, cfg, repo, logical_ids, findings):
        self.name = name
        self.cfg = cfg
        self.repo = repo
        self.logical_ids = logical_ids  # pipeline name -> logicalId for the translation set
        self.findings = findings
        self._ir_reported = set()

    def add(self, path, rule_id, severity, status, message):
        self.findings.append(Finding(self.name, "/".join(path), rule_id, severity, status, message))

    # -- bindings ------------------------------------------------------
    def bind_linked_service(self, ls_name, path, what):
        """Return a Binding or None (caller handles the unmapped case)."""
        b, why = resolve_linked_service(self.cfg, ls_name)
        if b:
            self.add(path, "A03", "auto", "applied", "%s: linked service '%s' -> %s." % (what, ls_name, b.describe()))
            self._check_ir(ls_name, path)
        return b, why

    def bind_sql_pool(self, pool, path):
        b, why = resolve_sql_pool(self.cfg, pool)
        if b:
            self.add(path, "A03", "auto", "applied", "SQL pool '%s' -> %s." % (pool, b.describe()))
        return b, why

    def _check_ir(self, ls_name, path):
        ir = self.repo.linked_service_ir(ls_name)
        if ir in AUTO_IR or ls_name in self._ir_reported:
            return
        self._ir_reported.add(ls_name)
        self.add(path, "R01", "review", "flagged",
                 "Linked service '%s' runs on integration runtime '%s'. If this is a self-hosted IR, the Fabric connection needs an on-premises data gateway." % (ls_name, ir))

    def pipeline_ref(self, name):
        if name in self.logical_ids:
            return self.logical_ids[name], "translated in this run"
        ext = self.cfg["pipelines"]["external"].get(name) or {}
        for key in ("logical_id", "pipeline_id"):
            if is_set(ext.get(key)):
                return ext[key], "mapped in pipelines.external"
        return None, None

    # -- unmapped handling ----------------------------------------------
    def unresolved(self, activity, path, rule_id, message):
        action = self.cfg["options"]["unmapped_action"]
        if action == "fail":
            self.add(path, rule_id, "manual", "error", message + " Translation stopped (unmapped_action: fail).")
            raise TranslationError(message)
        if action == "deactivate" and activity is not None:
            activity["state"] = "Inactive"
            activity["onInactiveMarkAs"] = self.cfg["options"]["inactive_mark_as"]
            message += " Activity set to Inactive (marked %s)." % self.cfg["options"]["inactive_mark_as"]
        self.add(path, rule_id, "manual", "flagged", message)
