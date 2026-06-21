"""
lr_parsers.py — NovaLang LR Parser Table Builders
Supports LR(0), SLR(1), CLR(1), and LALR(1) with full visualization data.
"""
from collections import defaultdict
from tokens import TOKENS

try:
    from parser import ParseError
except ImportError:
    class ParseError(Exception):
        pass


# ─── Expression parser ────────────────────────────────────────────────────────

def parse_expression_from(tokens, start):
    """Parse an expression from tokens[start:] using precedence climbing."""
    def precedence(op):
        return {'||':1,'&&':2,'==':3,'!=':3,'>':3,'<':3,'>=':3,'<=':3,
                '+':4,'-':4,'*':5,'/':5,'%':5}.get(op, 0)

    def parse_primary(i):
        if i >= len(tokens):
            raise ParseError('Unexpected end in expression')
        t = tokens[i]
        if t['type'] == TOKENS['INT_CONST']:
            return {'node':'Literal','type':'int','value':t['value']}, i+1
        if t['type'] == TOKENS['FLOAT_CONST']:
            return {'node':'Literal','type':'float','value':t['value']}, i+1
        if t['type'] == TOKENS['STRING_CONST']:
            return {'node':'Literal','type':'string','value':t['value']}, i+1
        if t['type'] == TOKENS['BOOL_CONST']:
            return {'node':'Literal','type':'bool','value':t['value']}, i+1
        if t['type'] == TOKENS['IDENTIFIER']:
            return {'node':'Identifier','name':t['value']}, i+1
        if t['type'] == TOKENS['LEFT_PAREN']:
            node, j = parse_expr(i+1)
            if j < len(tokens) and tokens[j]['type'] == TOKENS['RIGHT_PAREN']:
                return node, j+1
            raise ParseError('Missing ) in expression')
        raise ParseError(f'Unexpected token in primary: {t}')

    def parse_expr(i, min_prec=0):
        left, i = parse_primary(i)
        while i < len(tokens) and tokens[i]['type'] == TOKENS['OPERATOR']:
            op = tokens[i]['value']
            prec = precedence(op)
            if prec < min_prec:
                break
            i += 1
            right, i = parse_expr(i, prec+1)
            left = {'node':'BinaryOp','op':op,'left':left,'right':right}
        return left, i

    return parse_expr(start)


# ─── Grammar ──────────────────────────────────────────────────────────────────

NOVA_PRODS = [
    ("S'",               ['Program']),                                 # 0
    ('Program',          ['nova', 'Block', 'close']),                  # 1
    ('Program',          ['nova', 'Block']),                           # 2
    ('Block',            ['{', 'Stmts', '}']),                        # 3
    ('Stmts',            []),                                          # 4
    ('Stmts',            ['Stmts', 'Stmt']),                          # 5
    ('Stmt',             ['VarDecl']),                                 # 6
    ('Stmt',             ['Assignment']),                              # 7
    ('Stmt',             ['ShowStmt']),                                # 8
    ('Stmt',             ['IfStmt']),                                  # 9
    ('VarDecl',          ['Type', 'IDENT', 'EXPR', ';']),             # 10
    ('VarDecl',          ['Type', 'IDENT', ';']),                      # 11
    ('Type',             ['num']),                                     # 12
    ('Type',             ['decimal']),                                 # 13
    ('Type',             ['word']),                                    # 14
    ('Type',             ['letter']),                                  # 15
    ('Type',             ['flag']),                                    # 16
    ('Assignment',       ['IDENT', 'EXPR', ';']),                     # 17
    ('ShowStmt',         ['show', 'EXPR', ';']),                      # 18
    ('IfStmt',           ['check', 'EXPR', 'Block',                   # 19
                           'OptionalOtherwise']),
    ('OptionalOtherwise', []),                                         # 20
    ('OptionalOtherwise', ['otherwise', 'Block']),                     # 21
]


# ─── LR Table Builder ─────────────────────────────────────────────────────────

class LRTableBuilder:
    def __init__(self, prods, start_symbol):
        self.prods = prods
        self.start = start_symbol
        self.nts = sorted({p[0] for p in prods})
        all_rhs = {sym for _, rhs in prods for sym in rhs}
        self.terms = sorted(all_rhs - set(self.nts))
        self.prod_by_lhs = defaultdict(list)
        for idx, (A, rhs) in enumerate(prods):
            self.prod_by_lhs[A].append((idx, rhs))

    # ── FIRST / FOLLOW ────────────────────────────────────────────────────

    def compute_first(self):
        first = defaultdict(set)
        for t in self.terms:
            first[t].add(t)
        changed = True
        while changed:
            changed = False
            for A, rhs in self.prods:
                before = len(first[A])
                if not rhs:
                    first[A].add(None)
                else:
                    for sym in rhs:
                        first[A] |= (first[sym] - {None})
                        if None not in first[sym]:
                            break
                    else:
                        first[A].add(None)
                if len(first[A]) > before:
                    changed = True
        return first

    def compute_follow(self):
        first = self.compute_first()
        follow = defaultdict(set)
        follow[self.start].add('$')
        changed = True
        while changed:
            changed = False
            for A, rhs in self.prods:
                trailer = set(follow[A])
                for sym in reversed(rhs):
                    if sym in self.nts:
                        before = len(follow[sym])
                        follow[sym] |= trailer
                        if len(follow[sym]) > before:
                            changed = True
                        if None in first[sym]:
                            trailer = trailer | (first[sym] - {None})
                        else:
                            trailer = first[sym] - {None}
                    else:
                        trailer = {sym}
        return follow

    def first_of_string(self, symbols, first):
        """FIRST set of a symbol sequence (terminals end the chain)."""
        result = set()
        for s in symbols:
            sf = first.get(s, {s})
            result |= (sf - {None})
            if None not in sf:
                return result
        result.add(None)
        return result

    # ── LR(0) canonical collection ────────────────────────────────────────

    def closure0(self, items):
        C = set(items)
        wl = list(items)
        while wl:
            pi, dot = wl.pop()
            _, rhs = self.prods[pi]
            if dot < len(rhs) and rhs[dot] in self.nts:
                for idx, _ in self.prod_by_lhs[rhs[dot]]:
                    if (idx, 0) not in C:
                        C.add((idx, 0))
                        wl.append((idx, 0))
        return frozenset(C)

    def goto0(self, I, X):
        moved = {(pi, dot+1) for pi, dot in I
                 if dot < len(self.prods[pi][1]) and self.prods[pi][1][dot] == X}
        return self.closure0(moved) if moved else frozenset()

    def lr0_collection(self):
        I0 = self.closure0({(0, 0)})
        states, state_idx, trans = [I0], {I0: 0}, [{}]
        queue, syms = [0], self.nts + self.terms
        while queue:
            si = queue.pop(0)
            for X in syms:
                g = self.goto0(states[si], X)
                if not g:
                    continue
                if g not in state_idx:
                    state_idx[g] = len(states)
                    states.append(g)
                    trans.append({})
                    queue.append(len(states)-1)
                trans[si][X] = state_idx[g]
        return states, trans

    # ── CLR(1) canonical collection ───────────────────────────────────────

    def closure1(self, items, first):
        C = set(items)
        wl = list(items)
        while wl:
            pi, dot, la = wl.pop()
            _, rhs = self.prods[pi]
            if dot < len(rhs) and rhs[dot] in self.nts:
                B = rhs[dot]
                beta_la = list(rhs[dot+1:]) + [la]
                las = self.first_of_string(beta_la, first) - {None}
                for idx, _ in self.prod_by_lhs[B]:
                    for b in las:
                        item = (idx, 0, b)
                        if item not in C:
                            C.add(item)
                            wl.append(item)
        return frozenset(C)

    def goto1(self, I, X, first):
        moved = {(pi, dot+1, la) for pi, dot, la in I
                 if dot < len(self.prods[pi][1]) and self.prods[pi][1][dot] == X}
        return self.closure1(moved, first) if moved else frozenset()

    def lr1_collection(self):
        first = self.compute_first()
        I0 = self.closure1({(0, 0, '$')}, first)
        states, state_idx, trans = [I0], {I0: 0}, [{}]
        queue, syms = [0], self.nts + self.terms
        while queue:
            si = queue.pop(0)
            for X in syms:
                g = self.goto1(states[si], X, first)
                if not g:
                    continue
                if g not in state_idx:
                    state_idx[g] = len(states)
                    states.append(g)
                    trans.append({})
                    queue.append(len(states)-1)
                trans[si][X] = state_idx[g]
        return states, trans

    # ── LALR(1): merge CLR(1) states by core ─────────────────────────────

    def lalr1_from_lr1(self, lr1_states, lr1_trans):
        core_groups = defaultdict(list)
        for i, state in enumerate(lr1_states):
            core = frozenset((pi, dot) for pi, dot, la in state)
            core_groups[core].append(i)

        old2new = {}
        new_states = []
        for core, ois in sorted(core_groups.items(), key=lambda x: min(x[1])):
            ni = len(new_states)
            merged = defaultdict(set)
            for oi in ois:
                for pi, dot, la in lr1_states[oi]:
                    merged[(pi, dot)].add(la)
            merged_state = frozenset(
                (pi, dot, la) for (pi, dot), las in merged.items() for la in las)
            new_states.append(merged_state)
            for oi in ois:
                old2new[oi] = ni

        new_trans = [{} for _ in new_states]
        for oi, ot in enumerate(lr1_trans):
            ni = old2new[oi]
            for X, tgt in ot.items():
                new_trans[ni][X] = old2new[tgt]

        return new_states, new_trans

    # ── Table construction ─────────────────────────────────────────────────

    def make_lr0_tables(self, states, trans):
        action, goto = defaultdict(dict), defaultdict(dict)
        conflicts = []
        all_t = self.terms + ['$']
        for si, I in enumerate(states):
            for X, sj in trans[si].items():
                (action[si] if X in self.terms else goto[si])[X] = \
                    ('s', sj) if X in self.terms else sj
            for pi, dot in I:
                A, rhs = self.prods[pi]
                if dot == len(rhs):
                    if pi == 0:
                        action[si]['$'] = ('acc',)
                    else:
                        for b in all_t:
                            cur = action[si].get(b)
                            if cur and cur != ('r', pi):
                                conflicts.append(f'S{si}/{b}')
                            else:
                                action[si][b] = ('r', pi)
        return action, goto, conflicts

    def make_slr1_tables(self, states, trans):
        follow = self.compute_follow()
        action, goto = defaultdict(dict), defaultdict(dict)
        conflicts = []
        for si, I in enumerate(states):
            for X, sj in trans[si].items():
                if X in self.terms:
                    action[si][X] = ('s', sj)
                else:
                    goto[si][X] = sj
            for pi, dot in I:
                A, rhs = self.prods[pi]
                if dot == len(rhs):
                    if pi == 0:
                        action[si]['$'] = ('acc',)
                    else:
                        for b in follow[A]:
                            cur = action[si].get(b)
                            if cur and cur != ('r', pi):
                                conflicts.append(f'S{si}/{b}')
                            else:
                                action[si][b] = ('r', pi)
        return action, goto, conflicts

    def make_lr1_tables(self, states, trans):
        action, goto = defaultdict(dict), defaultdict(dict)
        conflicts = []
        for si, I in enumerate(states):
            for X, sj in trans[si].items():
                if X in self.terms:
                    action[si][X] = ('s', sj)
                else:
                    goto[si][X] = sj
            for pi, dot, la in I:
                A, rhs = self.prods[pi]
                if dot == len(rhs):
                    if pi == 0:
                        action[si]['$'] = ('acc',)
                    else:
                        cur = action[si].get(la)
                        if cur and cur != ('r', pi):
                            conflicts.append(f'S{si}/{la}')
                        else:
                            action[si][la] = ('r', pi)
        return action, goto, conflicts

    # ── Format items for JSON output ──────────────────────────────────────

    def _fmt0(self, pi, dot):
        A, rhs = self.prods[pi]
        before = list(rhs[:dot])
        after  = list(rhs[dot:])
        rhs_str = ' '.join(before + ['•'] + after) if (before or after) else '• (empty)'
        return f"{A} -> {rhs_str}"

    def states_json_lr0(self, states, trans):
        out = []
        for si, state in enumerate(states):
            items = sorted({self._fmt0(pi, dot) for pi, dot in state})
            out.append({'state': si, 'items': items,
                        'transitions': dict(sorted(trans[si].items()))})
        return out

    def states_json_lr1(self, states, trans):
        out = []
        for si, state in enumerate(states):
            groups = defaultdict(set)
            for pi, dot, la in state:
                groups[(pi, dot)].add(la)
            items = [f"{self._fmt0(pi, dot)},  [{'/'.join(sorted(las))}]"
                     for (pi, dot), las in sorted(groups.items())]
            out.append({'state': si, 'items': sorted(items),
                        'transitions': dict(sorted(trans[si].items()))})
        return out

    def tables_json(self, action, goto, n_states):
        all_t = sorted(set(t for d in action.values() for t in d)
                       | {'$'})
        all_nt = sorted(set(nt for d in goto.values() for nt in d
                            if nt != "S'"))

        def fmt_act(a):
            if a is None: return ''
            if a[0] == 's': return f's{a[1]}'
            if a[0] == 'r': return f'r{a[1]}'
            return 'acc'

        rows = []
        for si in range(n_states):
            row = {'state': si}
            for t in all_t:
                row[f'a_{t}'] = fmt_act(action[si].get(t))
            for nt in all_nt:
                g = goto[si].get(nt)
                row[f'g_{nt}'] = '' if g is None else str(g)
            rows.append(row)

        return {'terminals': all_t, 'nonterminals': all_nt, 'rows': rows}


# ─── Preprocessing: token stream → LR terminal stream ────────────────────────

def preprocess(tokens):
    out = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t['type'] == TOKENS['KEYWORD']:
            v = t['value']
            if v in ('nova','close','show','check','otherwise',
                     'num','decimal','word','letter','flag'):
                out.append({'sym': v})
                i += 1
                if v == 'show' and i < len(tokens) and \
                        tokens[i]['type'] == TOKENS['LEFT_PAREN']:
                    i += 1
                    expr, j = parse_expression_from(tokens, i)
                    out.append({'sym':'EXPR','ast':expr}); i = j
                    if i < len(tokens) and tokens[i]['type'] == TOKENS['RIGHT_PAREN']:
                        i += 1
                    continue
                if v == 'check' and i < len(tokens) and \
                        tokens[i]['type'] == TOKENS['LEFT_PAREN']:
                    i += 1
                    expr, j = parse_expression_from(tokens, i)
                    out.append({'sym':'EXPR','ast':expr}); i = j
                    if i < len(tokens) and tokens[i]['type'] == TOKENS['RIGHT_PAREN']:
                        i += 1
                    continue
                continue
            i += 1; continue

        symmap = {
            TOKENS['LEFT_BRACE']:'{', TOKENS['RIGHT_BRACE']:'}',
            TOKENS['LEFT_PAREN']:'(', TOKENS['RIGHT_PAREN']:')',
            TOKENS['SEMICOLON']:';', TOKENS['COMMA']:',',
        }
        if t['type'] in symmap:
            out.append({'sym': symmap[t['type']]}); i += 1; continue

        if t['type'] == TOKENS['IDENTIFIER']:
            if (i+1 < len(tokens) and tokens[i+1]['type'] == TOKENS['OPERATOR']
                    and tokens[i+1]['value'] == '='):
                out.append({'sym':'IDENT','val':t['value']}); i += 2
                expr, j = parse_expression_from(tokens, i)
                out.append({'sym':'EXPR','ast':expr}); i = j
                if i < len(tokens) and tokens[i]['type'] == TOKENS['SEMICOLON']:
                    out.append({'sym':';'}); i += 1
                continue
            out.append({'sym':'IDENT','val':t['value']}); i += 1; continue

        if t['type'] in (TOKENS['INT_CONST'], TOKENS['FLOAT_CONST'],
                         TOKENS['STRING_CONST'], TOKENS['BOOL_CONST']):
            ty = {'INT_CONST':'int','FLOAT_CONST':'float',
                  'STRING_CONST':'string','BOOL_CONST':'bool'}[t['type']]
            out.append({'sym':'LITERAL',
                        'ast':{'node':'Literal','type':ty,'value':t['value']}})
            i += 1; continue

        if t['type'] == TOKENS['OPERATOR']:
            out.append({'sym': t['value']}); i += 1; continue
        i += 1

    out.append({'sym':'$'})
    return out


# ─── Semantic actions ─────────────────────────────────────────────────────────

def _sem(A, rhs, pvs):
    """Build an AST node for a completed production."""
    if A == 'VarDecl':
        kind = pvs[0].get('ast', {}).get('sym') if pvs else None
        name = pvs[1].get('val') if len(pvs) >= 2 else None
        init = pvs[2].get('ast') if (len(pvs) >= 3 and
               len(rhs) >= 3 and rhs[2] == 'EXPR') else None
        return {'node':'VarDecl','kind':kind,'name':name,'init':init}
    if A == 'Assignment':
        return {'node':'Assignment','name':pvs[0].get('val'),
                'value':pvs[1].get('ast')}
    if A == 'ShowStmt':
        return {'node':'Show','expr':pvs[1].get('ast')}
    if A == 'IfStmt':
        return {'node':'If','cond':pvs[1].get('ast'),
                'then':pvs[2].get('ast') if len(pvs)>2 else [],
                'else':pvs[3].get('ast') if len(pvs)>3 else None}
    if A == 'Block':
        return {'node':'Block','stmts':pvs[1].get('ast',[])}
    if A == 'Stmts' and not rhs:
        return []
    if A == 'Stmts':
        prev = pvs[0].get('ast',[])
        stmt = pvs[1].get('ast')
        return prev + ([stmt] if stmt is not None else [])
    if A == "S'":
        return pvs[0].get('ast')
    if A == 'Program':
        blk = pvs[1].get('ast',{})
        return {'node':'Program','body':blk.get('stmts',[])}
    if A == 'Stmt':
        return pvs[0].get('ast')
    if A == 'Type':
        return {'sym': rhs[0]} if rhs else {}
    if A == 'OptionalOtherwise':
        return pvs[1].get('ast') if rhs else None
    return {'node':A,'parts':pvs}


# ─── LR runner with trace recording ──────────────────────────────────────────

def run_lr_parser(stream, action, goto, prods, max_steps=1000):
    """Run LR parser, recording each step for visualization."""
    syms     = [s['sym'] for s in stream]
    payloads = stream
    stack    = [0]
    vals     = []
    i        = 0
    trace    = []

    for _ in range(max_steps):
        state = stack[-1]
        a     = syms[i] if i < len(syms) else '$'

        stk_disp = ' '.join(str(s) for s in stack[-10:])
        if len(stack) > 10:
            stk_disp = '…' + stk_disp
        inp_disp = ' '.join(syms[i:i+10])
        if len(syms) > i+10:
            inp_disp += ' …'

        act = action.get(state, {}).get(a)

        if not act:
            trace.append({'step': len(trace)+1, 'stack': stk_disp,
                          'input': inp_disp, 'action': 'Error', 'type': 'error'})
            return None, trace, [f'Parse error in state {state} on "{a}"']

        if act[0] == 's':
            trace.append({'step': len(trace)+1, 'stack': stk_disp,
                          'input': inp_disp, 'action': f'Shift {act[1]}',
                          'type': 'shift'})
            stack.append(act[1])
            vals.append(payloads[i] if a in ('EXPR','LITERAL','IDENT')
                        else {'sym': a})
            i += 1

        elif act[0] == 'r':
            pi   = act[1]
            A, rhs = prods[pi]
            prod_txt = f"{A} -> {' '.join(rhs) if rhs else '(empty)'}"
            trace.append({'step': len(trace)+1, 'stack': stk_disp,
                          'input': inp_disp,
                          'action': f'Reduce [{pi}] {prod_txt}',
                          'type': 'reduce'})
            pvs = []
            for _ in range(len(rhs)):
                stack.pop()
                pvs.insert(0, vals.pop() if vals else {})
            node = _sem(A, rhs, pvs)
            stack.append(goto.get(stack[-1], {}).get(A, 0))
            vals.append({'ast': node})

        elif act[0] == 'acc':
            trace.append({'step': len(trace)+1, 'stack': stk_disp,
                          'input': a, 'action': 'Accept', 'type': 'accept'})
            ast = vals[-1].get('ast') if vals else None
            return ast, trace, []

    return None, trace, ['Max parse steps exceeded']


# ─── Full build function for visualization ────────────────────────────────────

def build_and_parse_full(tokens, mode='SLR1'):
    """
    Build LR tables for the given mode and parse tokens.
    Returns a dict with all data needed for visualization.
    mode: 'LR0' | 'SLR1' | 'CLR1' | 'LALR1'
    """
    stream = preprocess(tokens)
    prods  = NOVA_PRODS
    b      = LRTableBuilder(prods, "S'")

    # Grammar for display
    grammar_json = [
        {'index': i, 'lhs': A,
         'rhs': list(rhs) if rhs else ['(empty)'],
         'text': f"{A} -> {' '.join(rhs) if rhs else '(empty)'}"}
        for i, (A, rhs) in enumerate(prods)
    ]

    # FIRST / FOLLOW
    first  = b.compute_first()
    follow = b.compute_follow()
    first_json  = {k: sorted(v - {None}) + (['(eps)'] if None in v else [])
                   for k, v in first.items() if k in b.nts}
    follow_json = {k: sorted(v) for k, v in follow.items() if k in b.nts}

    # Build states & tables
    conflicts = []
    if mode == 'LR0':
        states, trans  = b.lr0_collection()
        action, goto, conflicts = b.make_lr0_tables(states, trans)
        states_json    = b.states_json_lr0(states, trans)
    elif mode == 'CLR1':
        states, trans  = b.lr1_collection()
        action, goto, conflicts = b.make_lr1_tables(states, trans)
        states_json    = b.states_json_lr1(states, trans)
    elif mode == 'LALR1':
        c1s, c1t       = b.lr1_collection()
        states, trans  = b.lalr1_from_lr1(c1s, c1t)
        action, goto, conflicts = b.make_lr1_tables(states, trans)
        states_json    = b.states_json_lr1(states, trans)
    else:  # SLR1 (default)
        states, trans  = b.lr0_collection()
        action, goto, conflicts = b.make_slr1_tables(states, trans)
        states_json    = b.states_json_lr0(states, trans)

    tables = b.tables_json(action, goto, len(states))

    # Parse with trace
    ast, trace, errors = run_lr_parser(stream, action, goto, prods)

    return {
        'mode':               mode,
        'grammar':            grammar_json,
        'terminals':          b.terms,
        'nonterminals':       b.nts,
        'first_sets':         first_json,
        'follow_sets':        follow_json,
        'item_sets':          states_json,
        'num_states':         len(states),
        'table_terminals':    tables['terminals'],
        'table_nonterminals': tables['nonterminals'],
        'action_table':       tables['rows'],
        'parse_trace':        trace,
        'ast':                ast,
        'errors':             errors,
        'conflicts':          conflicts,
    }


# ─── Backwards-compatible API ─────────────────────────────────────────────────

def build_and_parse(tokens, mode='SLR'):
    """Original API: returns (ast, errors)."""
    lrmode = {'SLR':'SLR1','LR0':'LR0','LALR':'LALR1','CLR':'CLR1'}.get(mode, 'SLR1')
    r = build_and_parse_full(tokens, lrmode)
    return r['ast'], r['errors']


def parse_with_mode(tokens, mode='SLR'):
    return build_and_parse(tokens, mode)
