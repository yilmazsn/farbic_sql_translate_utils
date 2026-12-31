"""Flow signature (to prove flow/logic is preserved) and the Execute Pipeline graph."""
from .activities import child_lists


def signature(activities, scope=()):
    """Ordered list of (scope, activity name, dependencies) for all nested activities."""
    out = []
    for a in activities or []:
        deps = tuple(sorted(
            (d.get("activity"), tuple(sorted(d.get("dependencyConditions") or [])))
            for d in a.get("dependsOn") or []))
        out.append((scope, a.get("name"), deps))
        for _holder, key, label in child_lists(a):
            out.extend(signature(_holder[key], scope + (a.get("name"), label)))
    return out


def pipeline_signature(props):
    return {
        "activities": signature(props.get("activities")),
        "parameters": props.get("parameters") or {},
        "variables": props.get("variables") or {},
    }


def diff_signatures(src, out):
    problems = []
    for key in ("parameters", "variables"):
        if src[key] != out[key]:
            problems.append("%s changed" % key)
    a, b = src["activities"], out["activities"]
    if len(a) != len(b):
        problems.append("activity count %d -> %d" % (len(a), len(b)))
    for x, y in zip(a, b):
        if x != y:
            problems.append("activity %s differs" % "/".join([str(s) for s in x[0]] + [str(x[1])]))
            break
    return problems


def execute_pipeline_refs(activities):
    """Child pipeline names referenced by Execute Pipeline activities (literal names only)."""
    refs = []
    for a in activities or []:
        if a.get("type") == "ExecutePipeline":
            name = ((a.get("typeProperties") or {}).get("pipeline") or {}).get("referenceName")
            if isinstance(name, str):
                refs.append(name)
        for holder, key, _label in child_lists(a):
            refs.extend(execute_pipeline_refs(holder[key]))
    return refs


def build_graph(repo):
    return dict((name, sorted(set(execute_pipeline_refs(p.get("properties", {}).get("activities")))))
                for name, p in repo.pipelines.items())


def closure(graph, selected, include_children=True):
    """Selected pipelines plus their children; returns (ordered names, missing children)."""
    seen, order, missing = set(), [], []
    stack = list(reversed(selected))
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if n not in graph:
            missing.append(n)
            continue
        order.append(n)
        if include_children:
            stack.extend(reversed(graph[n]))
    return order, missing


def find_cycles(graph, names):
    cycles = []
    state = {}

    def visit(n, stack):
        state[n] = 1
        stack.append(n)
        for c in graph.get(n, []):
            if c not in graph:
                continue
            if state.get(c) == 1:
                cycles.append(stack[stack.index(c):] + [c])
            elif state.get(c) is None:
                visit(c, stack)
        stack.pop()
        state[n] = 2

    for n in names:
        if state.get(n) is None:
            visit(n, [])
    return cycles


def deploy_order(graph, names):
    """Children before parents (post-order DFS); cycles are broken arbitrarily."""
    done, order = set(), []
    names_set = set(names)

    def visit(n, active):
        if n in done or n in active:
            return
        active.add(n)
        for c in graph.get(n, []):
            if c in names_set:
                visit(c, active)
        active.discard(n)
        done.add(n)
        order.append(n)

    for n in names:
        visit(n, set())
    return order
