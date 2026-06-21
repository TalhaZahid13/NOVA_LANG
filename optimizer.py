# optimizer.py — NovaLang TAC Optimizer
#
# Passes (applied in order):
#   1. Constant Propagation     — substitute known constant variables
#   2. Constant Folding         — evaluate constant expressions at compile time
#   3. Algebraic Simplification — x+0=x, x*1=x, x*0=0, x/1=x
#   4. Copy Propagation         — if a=b, replace a with b in subsequent uses
#   5. Dead Code Elimination    — remove unreachable instructions
#   6. Common Subexpression Elim— reuse already-computed results
#   7. Strength Reduction       — replace */2^n with shifts
#   8. Redundant Assignment     — strip x = x
#   9. Unused Temp Elimination  — remove temps never read after assignment

import copy
import math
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
    try:
        v = float(val)
        return int(v) if v == int(v) else v
    except (ValueError, TypeError):
        return None


def _fold(src1, op_sym, src2):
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

    if src1 in ('true', 'false') and src2 in ('true', 'false'):
        b1 = src1 == 'true'
        b2 = src2 == 'true'
        if op_sym == '&&':
            return 'true' if (b1 and b2) else 'false'
        if op_sym == '||':
            return 'true' if (b1 or b2) else 'false'

    return None


def _fmt_instr(instr):
    op = instr.get('op')
    if op == 'label':
        return f'{instr.get("label")}:'
    if op == 'assign':
        return f'    {instr["dest"]} = {instr["src1"]}'
    if op == 'binop':
        return f'    {instr["dest"]} = {instr["src1"]} {instr["op_sym"]} {instr["src2"]}'
    if op in ('shift_left', 'shift_right'):
        sym = '<<' if op == 'shift_left' else '>>'
        return f'    {instr["dest"]} = {instr["src1"]} {sym} {instr["src2"]}'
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


# ── Individual passes ──────────────────────────────────────────────────────────

def _pass_constant_folding(instrs):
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
                        f'Constant Folding: {instr["dest"]} = {s1} {instr["op_sym"]} {s2}'
                        f'  ->  {instr["dest"]} = {folded}')
                    instr = {'op': 'assign', 'dest': instr['dest'], 'src1': folded}
        elif instr['op'] == 'unary_neg':
            s1 = instr.get('src1', '')
            n  = _to_num(s1)
            if n is not None:
                r = str(int(-n) if n == int(n) else -n)
                changes.append(f'Constant Folding: {instr["dest"]} = -{s1}  ->  {instr["dest"]} = {r}')
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': r}
        elif instr['op'] == 'unary_not':
            s1 = instr.get('src1', '')
            if s1 in ('true', 'false'):
                r = 'false' if s1 == 'true' else 'true'
                changes.append(f'Constant Folding: {instr["dest"]} = !{s1}  ->  {instr["dest"]} = {r}')
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': r}
        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_constant_propagation(instrs):
    changes = []
    out = []
    const_map = {}

    def subst(val):
        return const_map.get(val, val) if val and not _is_const(val) else val

    for instr in instrs:
        instr = copy.copy(instr)
        op = instr['op']

        if op == 'assign':
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                changes.append(
                    f'Constant Propagation: "{instr["src1"]}" -> "{s1}" in assignment to "{instr["dest"]}"')
                instr['src1'] = s1
            if _is_const(s1):
                const_map[instr['dest']] = s1
            else:
                const_map.pop(instr['dest'], None)

        elif op == 'binop':
            s1 = subst(instr.get('src1'))
            s2 = subst(instr.get('src2'))
            if s1 != instr.get('src1'):
                changes.append(f'Constant Propagation: src1 "{instr["src1"]}" -> "{s1}"')
                instr['src1'] = s1
            if s2 != instr.get('src2'):
                changes.append(f'Constant Propagation: src2 "{instr["src2"]}" -> "{s2}"')
                instr['src2'] = s2
            const_map.pop(instr['dest'], None)

        elif op in ('print', 'param', 'if_false', 'if_true', 'return'):
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                changes.append(f'Constant Propagation: "{instr["src1"]}" -> "{s1}"')
                instr['src1'] = s1

        elif op in ('unary_neg', 'unary_not'):
            s1 = subst(instr.get('src1'))
            if s1 != instr.get('src1'):
                instr['src1'] = s1
            const_map.pop(instr.get('dest', ''), None)

        elif op in ('read', 'call'):
            const_map.pop(instr.get('dest', ''), None)

        elif op == 'label':
            const_map.clear()

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_algebraic_simplification(instrs):
    """x+0=x, 0+x=x, x-0=x, x*1=x, 1*x=x, x*0=0, 0*x=0, x/1=x."""
    changes = []
    out = []

    for instr in instrs:
        instr = copy.copy(instr)
        if instr['op'] == 'binop':
            s1   = instr.get('src1', '')
            s2   = instr.get('src2', '')
            op   = instr.get('op_sym', '')
            dest = instr.get('dest', '')
            n1   = _to_num(s1)
            n2   = _to_num(s2)
            new_src = None

            if op in ('+', '-') and n2 == 0:
                new_src = s1
                changes.append(f'Algebraic Simplification: {dest} = {s1} {op} 0  ->  {dest} = {s1}')
            elif op == '+' and n1 == 0:
                new_src = s2
                changes.append(f'Algebraic Simplification: {dest} = 0 + {s2}  ->  {dest} = {s2}')
            elif op == '*' and n2 == 1:
                new_src = s1
                changes.append(f'Algebraic Simplification: {dest} = {s1} * 1  ->  {dest} = {s1}')
            elif op == '*' and n1 == 1:
                new_src = s2
                changes.append(f'Algebraic Simplification: {dest} = 1 * {s2}  ->  {dest} = {s2}')
            elif op == '*' and n2 == 0:
                new_src = '0'
                changes.append(f'Algebraic Simplification: {dest} = {s1} * 0  ->  {dest} = 0')
            elif op == '*' and n1 == 0:
                new_src = '0'
                changes.append(f'Algebraic Simplification: {dest} = 0 * {s2}  ->  {dest} = 0')
            elif op == '/' and n2 == 1:
                new_src = s1
                changes.append(f'Algebraic Simplification: {dest} = {s1} / 1  ->  {dest} = {s1}')

            if new_src is not None:
                instr = {'op': 'assign', 'dest': dest, 'src1': new_src}

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_copy_propagation(instrs):
    """If a = b (var-to-var copy), replace subsequent uses of a with b."""
    changes = []
    out = []
    copy_map = {}

    def chase(val):
        seen = set()
        while val in copy_map and val not in seen:
            seen.add(val)
            val = copy_map[val]
        return val

    def subst(val):
        if val and not _is_const(val):
            new_val = chase(val)
            return new_val
        return val

    for instr in instrs:
        instr = copy.copy(instr)
        op = instr['op']

        if op == 'assign':
            s1 = subst(instr.get('src1', ''))
            if s1 != instr.get('src1', '') and not _is_const(instr.get('src1', '')):
                changes.append(
                    f'Copy Propagation: "{instr["src1"]}" -> "{s1}" in assignment to "{instr["dest"]}"')
                instr['src1'] = s1
            # Record copy only when rhs is a non-const variable different from lhs
            if not _is_const(s1) and s1 and s1 != instr['dest']:
                copy_map[instr['dest']] = s1
            else:
                copy_map.pop(instr['dest'], None)

        elif op == 'binop':
            for attr in ('src1', 'src2'):
                orig = instr.get(attr, '')
                new_v = subst(orig)
                if new_v != orig:
                    changes.append(f'Copy Propagation: "{orig}" -> "{new_v}" in "{instr["dest"]} = ..."')
                    instr[attr] = new_v
            copy_map.pop(instr.get('dest', ''), None)

        elif op in ('print', 'param', 'if_false', 'if_true', 'return', 'unary_neg', 'unary_not'):
            orig = instr.get('src1', '')
            new_v = subst(orig)
            if new_v != orig:
                changes.append(f'Copy Propagation: "{orig}" -> "{new_v}"')
                instr['src1'] = new_v
            if op in ('unary_neg', 'unary_not'):
                copy_map.pop(instr.get('dest', ''), None)

        elif op in ('read', 'call'):
            copy_map.pop(instr.get('dest', ''), None)

        elif op == 'label':
            copy_map.clear()

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_dead_code_elimination(instrs):
    """Remove unreachable instructions (after unconditional jump/return)."""
    changes = []
    out = []
    dead = False

    for instr in instrs:
        op = instr['op']
        if op in ('label', 'func_end', 'func_begin'):
            dead = False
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
    """Common Subexpression Elimination."""
    changes = []
    out = []
    expr_map = {}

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
                    f'CSE: "{instr["dest"]} = {key[0]} {key[1]} {key[2]}"  reuses  "{cached}"')
                instr = {'op': 'assign', 'dest': instr['dest'], 'src1': cached}
            else:
                expr_map[key] = instr['dest']
                invalidate(instr['dest'])
        elif op in ('assign', 'read', 'call'):
            invalidate(instr.get('dest', ''))
        elif op == 'label':
            expr_map.clear()

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_strength_reduction(instrs):
    """Replace x*2^n with x<<n and x/2^n with x>>n."""
    changes = []
    out = []

    def _is_pow2(n):
        return n is not None and n > 1 and int(n) == n and (int(n) & (int(n) - 1)) == 0

    for instr in instrs:
        instr = copy.copy(instr)
        if instr['op'] == 'binop':
            s1   = instr.get('src1', '')
            s2   = instr.get('src2', '')
            op   = instr.get('op_sym', '')
            dest = instr.get('dest', '')
            n2   = _to_num(s2)

            if op == '*' and _is_pow2(n2):
                shift = int(math.log2(int(n2)))
                changes.append(
                    f'Strength Reduction: {dest} = {s1} * {int(n2)}  ->  {dest} = {s1} << {shift}')
                instr = {'op': 'shift_left', 'dest': dest, 'src1': s1, 'src2': str(shift),
                         'op_sym': '<<', 'text': f'    {dest} = {s1} << {shift}'}
                out.append(instr)
                continue

            if op == '/' and _is_pow2(n2):
                shift = int(math.log2(int(n2)))
                changes.append(
                    f'Strength Reduction: {dest} = {s1} / {int(n2)}  ->  {dest} = {s1} >> {shift}')
                instr = {'op': 'shift_right', 'dest': dest, 'src1': s1, 'src2': str(shift),
                         'op_sym': '>>', 'text': f'    {dest} = {s1} >> {shift}'}
                out.append(instr)
                continue

        instr['text'] = _fmt_instr(instr)
        out.append(instr)
    return out, changes


def _pass_redundant_assign(instrs):
    """Remove x = x assignments."""
    changes = []
    out = []
    for instr in instrs:
        if instr.get('op') == 'assign':
            dest = instr.get('dest', '')
            src1 = instr.get('src1', '')
            if dest == src1:
                changes.append(f'Redundant Assignment Removed: {dest} = {src1}')
                continue
        out.append(instr)
    return out, changes


def _pass_unused_temp_elimination(instrs):
    """Remove assignments to temporaries (t1, t2, …) that are never read."""
    # Collect every var that appears as a source operand anywhere
    used_as_src = set()
    for instr in instrs:
        for attr in ('src1', 'src2'):
            v = instr.get(attr)
            if v and not _is_const(v):
                used_as_src.add(v)
        for a in (instr.get('args') or []):
            if a and not _is_const(a):
                used_as_src.add(a)

    changes = []
    out = []
    for instr in instrs:
        op   = instr.get('op')
        dest = instr.get('dest', '') or ''
        # Only eliminate pure temp variables (t\d+), never user variables
        is_temp = dest.startswith('t') and dest[1:].isdigit()
        # Only eliminate pure-value ops (assign, binop, shifts, unary) — never call/read
        is_pure = op in ('assign', 'binop', 'shift_left', 'shift_right',
                         'unary_neg', 'unary_not')
        if is_temp and is_pure and dest not in used_as_src:
            changes.append(f'Unused Temp Eliminated: {instr.get("text", "").strip()} ({dest} never read)')
            continue
        out.append(instr)
    return out, changes


# ── Basic Block / CFG Analysis ────────────────────────────────────────────────

def compute_cfg(instrs):
    """Identify leaders, build basic blocks, and build the control-flow graph.

    Returns:
        {
          'leaders': [{'index':int,'text':str,'reason':str}, ...],
          'blocks':  [{'id':str,'start':int,'end':int,
                       'instructions':[str,...], 'ops':[str,...],
                       'label':str|None,
                       'successors':[str,...], 'predecessors':[str,...]}, ...],
          'edges':   [{'from':str,'to':str,'type':str}, ...],
        }
    """
    if not instrs:
        return {'leaders': [], 'blocks': [], 'edges': []}

    n = len(instrs)

    # Map label name -> instruction index
    label_to_idx = {}
    for i, instr in enumerate(instrs):
        if instr.get('op') == 'label':
            lbl = instr.get('label', '')
            if lbl:
                label_to_idx[lbl] = i

    # ── Step 1: Mark leaders ──────────────────────────────────────────────────
    is_leader = [False] * n
    leader_reason = [''] * n

    def mark(idx, reason):
        if 0 <= idx < n and not is_leader[idx]:
            is_leader[idx] = True
            leader_reason[idx] = reason

    mark(0, 'First instruction of the program')

    for i, instr in enumerate(instrs):
        op = instr.get('op', '')
        if op == 'func_begin':
            mark(i, 'Function entry point')
            if i + 1 < n:
                mark(i + 1, 'Instruction follows function begin')
        if op in ('jump', 'if_false', 'if_true'):
            target = instr.get('target', '')
            if target in label_to_idx:
                mark(label_to_idx[target], f'Jump target from instruction {i + 1}')
            if i + 1 < n:
                mark(i + 1, f'Instruction follows branch at line {i + 1}')
        if op in ('return', 'func_end'):
            if i + 1 < n:
                mark(i + 1, f'Instruction follows return/endfunc at line {i + 1}')

    leader_indices = [i for i in range(n) if is_leader[i]]

    leaders_info = []
    for i in leader_indices:
        leaders_info.append({
            'index': i,
            'line':  i + 1,
            'text':  instrs[i].get('text', '').strip(),
            'op':    instrs[i].get('op', ''),
            'reason': leader_reason[i],
        })

    # ── Step 2: Build basic blocks ────────────────────────────────────────────
    blocks = []
    for k, start in enumerate(leader_indices):
        end = (leader_indices[k + 1] - 1) if k + 1 < len(leader_indices) else n - 1
        block_instrs = instrs[start:end + 1]
        bid   = f'B{k}'
        label = instrs[start].get('label') if instrs[start].get('op') == 'label' else None
        blocks.append({
            'id':           bid,
            'index':        k,
            'start':        start,
            'end':          end,
            'instructions': [i.get('text', '').strip() for i in block_instrs],
            'ops':          [i.get('op', '') for i in block_instrs],
            'label':        label,
            'successors':   [],
            'predecessors': [],
        })

    # instruction index -> block id
    idx_to_bid = {}
    for b in blocks:
        for i in range(b['start'], b['end'] + 1):
            idx_to_bid[i] = b['id']

    bid_to_block = {b['id']: b for b in blocks}

    # ── Step 3: Build CFG edges ───────────────────────────────────────────────
    edges = []

    def add_edge(src, dst, etype):
        if src and dst and src != dst:
            edges.append({'from': src, 'to': dst, 'type': etype})
            if dst not in bid_to_block[src]['successors']:
                bid_to_block[src]['successors'].append(dst)
            if src not in bid_to_block[dst]['predecessors']:
                bid_to_block[dst]['predecessors'].append(src)

    for k, b in enumerate(blocks):
        last  = instrs[b['end']]
        last_op = last.get('op', '')

        if last_op == 'jump':
            target = last.get('target', '')
            if target in label_to_idx:
                add_edge(b['id'], idx_to_bid.get(label_to_idx[target]), 'unconditional')

        elif last_op in ('if_false', 'if_true'):
            target = last.get('target', '')
            if target in label_to_idx:
                add_edge(b['id'], idx_to_bid.get(label_to_idx[target]), 'conditional-true')
            if k + 1 < len(blocks):
                add_edge(b['id'], blocks[k + 1]['id'], 'fall-through')

        elif last_op in ('return', 'func_end'):
            pass  # terminal — no outgoing edges

        else:
            if k + 1 < len(blocks):
                add_edge(b['id'], blocks[k + 1]['id'], 'fall-through')

    return {
        'leaders': leaders_info,
        'blocks':  blocks,
        'edges':   edges,
    }


# ── Public API ─────────────────────────────────────────────────────────────────

def optimize(instrs):
    """Run all optimization passes on a TAC instruction list.

    Returns:
        {
          'before':              list[dict],
          'after':               list[dict],
          'changes':             list[str],
          'stats':               dict,          # per-pass counts
          'applied_optimizations': list[str],   # passes that changed something
          'before_count':        int,
          'after_count':         int,
          'removed':             int,
          'reduction_pct':       float,
        }
    """
    before  = copy.deepcopy(instrs)
    current = copy.deepcopy(instrs)
    all_changes = []

    stats = {
        'Constant Propagation':             0,
        'Constant Folding':                 0,
        'Algebraic Simplification':         0,
        'Copy Propagation':                 0,
        'Dead Code Elimination':            0,
        'Common Subexpression Elimination': 0,
        'Strength Reduction':               0,
        'Redundant Assignment Removal':     0,
        'Unused Temp Elimination':          0,
    }

    def _run(fn, key):
        nonlocal current
        current, ch = fn(current)
        all_changes.extend(ch)
        stats[key] += len(ch)

    # Round 1 — propagate then fold
    _run(_pass_constant_propagation,    'Constant Propagation')
    _run(_pass_constant_folding,        'Constant Folding')
    # Round 2 — cascade newly-folded constants
    _run(_pass_constant_propagation,    'Constant Propagation')
    _run(_pass_constant_folding,        'Constant Folding')
    # Algebraic rules (after constants are known)
    _run(_pass_algebraic_simplification,'Algebraic Simplification')
    # Copy propagation
    _run(_pass_copy_propagation,        'Copy Propagation')
    # Structural / control-flow passes
    _run(_pass_dead_code_elimination,   'Dead Code Elimination')
    _run(_pass_cse,                     'Common Subexpression Elimination')
    # Machine-level strength
    _run(_pass_strength_reduction,      'Strength Reduction')
    # Cleanup
    _run(_pass_redundant_assign,        'Redundant Assignment Removal')
    _run(_pass_unused_temp_elimination, 'Unused Temp Elimination')

    before_count = len(before)
    after_count  = len(current)
    removed      = before_count - after_count
    reduction_pct = round(removed / before_count * 100, 1) if before_count else 0.0

    applied = [name for name, cnt in stats.items() if cnt > 0]
    cfg     = compute_cfg(current)   # CFG computed on the optimized IR

    return {
        'before':               before,
        'after':                current,
        'changes':              all_changes,
        'stats':                stats,
        'applied_optimizations': applied,
        'before_count':         before_count,
        'after_count':          after_count,
        'removed':              removed,
        'reduction_pct':        reduction_pct,
        'cfg':                  cfg,
    }
