# optimizer.py — NovaLang TAC Optimizer
#
# Passes (applied in order):
#   1. Constant Folding          — evaluate constant expressions at compile time
#   2. Constant Propagation      — substitute known constant variables
#   3. Dead Code Elimination     — remove unreachable instructions
#   4. Common Subexpression Elim — reuse already-computed results
#   5. Redundant Assignment Removal — strip x = x and unused assignments

import copy
import operator as _op


_ARITH_OPS = {
    '+': _op.add, '-': _op.sub, '*': _op.mul,
    '/': _op.truediv, '%': _op.mod,
}
_CMP_OPS = {
    '==': _op.eq, '!=': _op.ne,
    '>':  _op.gt, '<':  _op.lt,
    '>=': _op.ge, '<=': _op.le,
}


def _is_const(val):
    """True if val is a TAC literal (numeric string, quoted string, bool literal)."""
    if val is None:
        return False
    if val in ('true', 'false'):
        return True
    if val.startswith('"') and val.endswith('"'):
        return True
    try:
        float(val)
        return True
    except ValueError:
        return False


def _to_num(val):
    """Parse a TAC numeric literal to Python int/float (or None)."""
    try:
        v = float(val)
        return int(v) if v == int(v) else v
    except (ValueError, TypeError):
        return None


def _fold(src1, op_sym, src2):
    """Attempt constant folding; return new value string or None."""
    n1 = _to_num(src1)
    n2 = _to_num(src2)

    if n1 is not None and n2 is not None:
        try:
            if op_sym in _ARITH_OPS:
                if op_sym == '/' and n2 == 0:
                    return None
                result = _ARITH_OPS[op_sym](n1, n2)
                if isinstance(result, float) and result == int(result):
                    result = int(result)
                return str(result)
            if op_sym in _CMP_OPS:
                return 'true' if _CMP_OPS[op_sym](n1, n2) else 'false'
        except Exception:
            return None

    # Boolean logic
    if src1 in ('true', 'false') and src2 in ('true', 'false'):
        b1 = src1 == 'true'
        b2 = src2 == 'true'
        if op_sym == '&&':
            return 'true' if (b1 and b2) else 'false'
        if op_sym == '||':
            return 'true' if (b1 or b2) else 'false'

    return None


def _fmt_instr(instr):
    """Rebuild the 'text' field from the current data."""
    op = instr.get('op')
    if op == 'label':
        return f'{instr.get("label")}:'
    if op == 'assign':
        return f'    {instr["dest"]} = {instr["src1"]}'
    if op == 'binop':
        return f'    {instr["dest"]} = {instr["src1"]} {instr["op_sym"]} {instr["src2"]}'
    if op == 'unary_neg':
        return f'    {instr["dest"]} = -{instr["src1"]}'
    if op == 'unary_not':
        return f'    {instr["dest"]} = !{instr["src1"]}'
    if op == 'jump':
        return f'    goto {instr["target"]}'
    if op == 'if_false':
        return f'    if_false {instr["src1"]} goto {instr["target"]}'
    if op == 'if_true':
        return f'    if_true {instr["src1"]} goto {instr["target"]}'
    if op == 'print':
        return f'    print {instr["src1"]}'
    if op == 'read':
        return f'    read {instr["dest"]}'
    if op == 'param':
        return f'    param {instr["src1"]}'
    if op == 'call':
        args = instr.get('args') or []
        if instr.get('dest'):
            return f'    {instr["dest"]} = call {instr["func"]}, {len(args)}'
        return f'    call {instr["func"]}, {len(args)}'
    if op == 'return':
        s = instr.get('src1')
        return f'    return {s}' if s else '    return'
    if op == 'func_begin':
        args = ', '.join(instr.get('args') or [])
        return f'\nfunc {instr["func"]}({args}):'
    if op == 'func_end':
        return 'endfunc\n'
    return instr.get('text', '')


# ── Individual passes ─────────────────────────────────────────────────────────

def _pass_constant_folding(instrs):
    """Evaluate binary/unary operations on literal operands."""
    changes = []
    out = []
    for instr in instrs:
        instr = copy.copy(instr)
        if instr['op'] == 'binop':
            s1 = instr.get('src1', '')
            s2 = instr.get('src2', '')
            if _is_const(s1) and _is_const(s2):
                folded = _fold(s1, instr.get('op_sym'), s2)
                if folded is not None:
                    changes.append(
                        f'Constant Folding: "{instr["dest"]} = {s1} {instr["op_sym"]} {s2}"'
                        f' → "{instr["dest"]} = {folded}"')
                    instr = {'op': 'assign', 'dest': instr['dest'], 'src1': folded}
        elif instr['op'] == 'unary_neg':
            s1 = instr.get('src1', '')
            n  = _to_num(s1)
            if n is not None:
                r = str(-n if n != int(n) else int(-n))
                changes.append(
                    f'Constant Folding: "{instr["dest"]} = -{s1}" → "{instr["dest"]} = {r}"')
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': r}
        elif instr['op'] == 'unary_not':
            s1 = instr.get('src1', '')
            if s1 in ('true', 'false'):
                r = 'false' if s1 == 'true' else 'true'
                changes.append(
                    f'Constant Folding: "{instr["dest"]} = !{s1}" → "{instr["dest"]} = {r}"')
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': r}
        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_constant_propagation(instrs):
    """Substitute variables that hold known constant values."""
    changes = []
    out = []
    const_map = {}   # var -> constant string

    def subst(val):
        return const_map.get(val, val) if val and not _is_const(val) else val

    for instr in instrs:
        instr = copy.copy(instr)
        op = instr['op']

        if op == 'assign':
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                changes.append(
                    f'Constant Propagation: replaced "{instr["src1"]}"'
                    f' with "{s1}" in assignment to "{instr["dest"]}"')
                instr['src1'] = s1
            if _is_const(s1):
                const_map[instr['dest']] = s1
            else:
                const_map.pop(instr['dest'], None)

        elif op == 'binop':
            s1 = subst(instr.get('src1'))
            s2 = subst(instr.get('src2'))
            changed = False
            if s1 != instr.get('src1'):
                changes.append(
                    f'Constant Propagation: src1 "{instr["src1"]}" → "{s1}"'
                    f' in "{instr["dest"]} = ..."')
                instr['src1'] = s1; changed = True
            if s2 != instr.get('src2'):
                changes.append(
                    f'Constant Propagation: src2 "{instr["src2"]}" → "{s2}"'
                    f' in "{instr["dest"]} = ..."')
                instr['src2'] = s2; changed = True
            const_map.pop(instr['dest'], None)

        elif op in ('print', 'param', 'if_false', 'if_true', 'return'):
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                changes.append(
                    f'Constant Propagation: "{instr["src1"]}" → "{s1}"')
                instr['src1'] = s1

        elif op in ('unary_neg', 'unary_not'):
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                instr['src1'] = s1
            const_map.pop(instr.get('dest', ''), None)

        # Any write to a variable invalidates its constant status
        elif op in ('read', 'call'):
            const_map.pop(instr.get('dest', ''), None)

        elif op == 'label':
            # At control-flow merges we can't safely propagate
            const_map.clear()

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_dead_code_elimination(instrs):
    """Remove instructions that can never be reached."""
    changes = []
    out = []
    dead = False   # True after unconditional jump / return (until next label)

    for instr in instrs:
        op = instr['op']
        if op == 'label':
            dead = False   # label is always reachable (something can jump here)
            out.append(instr)
            continue
        if dead:
            changes.append(f'Dead Code Eliminated: "{instr.get("text", "").strip()}"')
            continue
        out.append(instr)
        if op in ('jump', 'return'):
            dead = True

    return out, changes


def _pass_cse(instrs):
    """Common Subexpression Elimination — reuse previously computed exprs."""
    changes = []
    out = []
    # Maps (src1, op_sym, src2) -> dest temp name
    expr_map = {}
    # Variables that have been written since the expr was computed
    # (invalidates the cached result)

    def invalidate(var):
        to_del = [k for k, v in expr_map.items() if var in (k[0], k[2])]
        for k in to_del:
            del expr_map[k]

    for instr in instrs:
        instr = copy.copy(instr)
        op = instr['op']

        if op == 'binop':
            key = (instr.get('src1'), instr.get('op_sym'), instr.get('src2'))
            if key in expr_map:
                cached = expr_map[key]
                changes.append(
                    f'CSE: "{instr["dest"]} = {key[0]} {key[1]} {key[2]}"'
                    f' reuses "{cached}"')
                # Replace with simple copy assignment
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': cached}
                instr['text'] = _fmt_instr(instr)
            else:
                expr_map[key] = instr['dest']
                invalidate(instr['dest'])
                instr['text'] = _fmt_instr(instr)

        elif op in ('assign', 'read', 'call'):
            invalidate(instr.get('dest', ''))
            instr['text'] = _fmt_instr(instr)

        elif op == 'label':
            expr_map.clear()   # conservative: clear at any branch target
            instr['text'] = _fmt_instr(instr)
        else:
            instr['text'] = _fmt_instr(instr)

        out.append(instr)
    return out, changes


def _pass_redundant_assign(instrs):
    """Remove assignments of the form  x = x."""
    changes = []
    out = []
    for instr in instrs:
        op = instr.get('op')
        if op == 'assign':
            dest = instr.get('dest', '')
            src1 = instr.get('src1', '')
            if dest == src1:
                changes.append(f'Redundant Assignment Removed: "{dest} = {src1}"')
                continue   # skip this instruction
        out.append(instr)
    return out, changes


# ── Public API ────────────────────────────────────────────────────────────────

def optimize(instrs):
    """Run all five optimization passes on a TAC instruction list.

    Returns:
        {
          'before':  list[dict],   # original instructions
          'after':   list[dict],   # optimized instructions
          'changes': list[str],    # human-readable log of what was changed
          'stats':   dict          # counts per pass
        }
    """
    before  = copy.deepcopy(instrs)
    current = copy.deepcopy(instrs)
    all_changes = []
    stats = {}

    # Correct pass order:
    #   propagation → folding → propagation (2nd) → folding (2nd) → DCE → CSE → redundant
    #
    # Two rounds of propagation+folding are required because:
    #   Round 1:  "t1 = a + b"  →  propagate a→1,b→2  →  "t1 = 1 + 2"  →  fold  →  "t1 = 3"
    #   Round 2:  "sum = t1"    →  propagate t1→3      →  "sum = 3"
    #             "print sum"   →  propagate sum→3     →  "print 3"
    # Without round 2, sum/print still hold variable names even though the value is known.

    stats = {
        'Constant Propagation':            0,
        'Constant Folding':                0,
        'Dead Code Elimination':           0,
        'Common Subexpression Elimination':0,
        'Redundant Assignment Removal':    0,
    }

    def _run(fn, key):
        nonlocal current
        current, ch = fn(current)
        all_changes.extend(ch)
        stats[key] += len(ch)

    # Round 1
    _run(_pass_constant_propagation, 'Constant Propagation')
    _run(_pass_constant_folding,     'Constant Folding')
    # Round 2 — cascade newly-folded constants through the rest of the IR
    _run(_pass_constant_propagation, 'Constant Propagation')
    _run(_pass_constant_folding,     'Constant Folding')
    # Structural passes
    _run(_pass_dead_code_elimination, 'Dead Code Elimination')
    _run(_pass_cse,                   'Common Subexpression Elimination')
    _run(_pass_redundant_assign,      'Redundant Assignment Removal')

    return {
        'before':  before,
        'after':   current,
        'changes': all_changes,
        'stats':   stats,
    }
