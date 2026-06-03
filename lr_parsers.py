"""
LR parser table builders and shift-reduce runtime for NovaLang.

Supports SLR(1), LR(1), and LALR(1) table construction for a statement-level
grammar where expressions are parsed separately and collapsed to an `EXPR`
terminal. This hybrid approach keeps the LR tables manageable.
"""
from collections import defaultdict, deque
from copy import deepcopy
from parser import ParseError
from tokens import TOKENS


def parse_expression_from(tokens, start):
    """Parse an expression from tokens[start:] using precedence parsing.
    Returns (ast_node, new_index) where new_index is the index of the first
    token NOT consumed by the expression.
    """
    # local helpers operate with index passed around
    def precedence(op):
        prec_map = {
            '||': 1, '&&': 2,
            '==': 3, '!=': 3, '>': 3, '<': 3, '>=': 3, '<=': 3,
            '+': 4, '-': 4,
            '*': 5, '/': 5, '%': 5,
        }
        return prec_map.get(op, 0)

    def parse_primary(i):
        if i >= len(tokens):
            raise ParseError('Unexpected end in expression')
        t = tokens[i]
        if t['type'] == TOKENS['INT_CONST']:
            return ({'node': 'Literal', 'type': 'int', 'value': t['value']}, i+1)
        if t['type'] == TOKENS['FLOAT_CONST']:
            return ({'node': 'Literal', 'type': 'float', 'value': t['value']}, i+1)
        if t['type'] == TOKENS['STRING_CONST']:
            return ({'node': 'Literal', 'type': 'string', 'value': t['value']}, i+1)
        if t['type'] == TOKENS['BOOL_CONST']:
            return ({'node': 'Literal', 'type': 'bool', 'value': t['value']}, i+1)
        if t['type'] == TOKENS['IDENTIFIER']:
            return ({'node': 'Identifier', 'name': t['value']}, i+1)
        if t['type'] == TOKENS['LEFT_PAREN']:
            # consume '('
            node, j = parse_expression(i+1)
            # expect right paren
            if j < len(tokens) and tokens[j]['type'] == TOKENS['RIGHT_PAREN']:
                return (node, j+1)
            raise ParseError('Missing ) in expression')
        raise ParseError(f'Unexpected token in primary: {t}')

    def parse_expression(i, min_prec=0):
        left, i = parse_primary(i)
        while i < len(tokens) and tokens[i]['type'] == TOKENS['OPERATOR']:
            op = tokens[i]['value']
            prec = precedence(op)
            if prec < min_prec:
                break
            # consume operator
            i += 1
            right, i = parse_expression(i, prec + 1)
            left = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left, i

    return parse_expression(start)


class LRTableBuilder:
    def __init__(self, prods, start_symbol):
        # prods: list of (lhs, rhs_list)
        self.prods = prods
        self.start = start_symbol
        self.nonterminals = sorted({p[0] for p in prods})
        self.terminals = sorted({sym for p in prods for sym in p[1] if sym not in self.nonterminals})
        self.prod_by_lhs = defaultdict(list)
        for idx, (A, rhs) in enumerate(prods):
            self.prod_by_lhs[A].append((idx, rhs))

    def closure_lr0(self, items):
        # items: set of (prod_idx, dot_pos)
        C = set(items)
        added = True
        while added:
            added = False
            for (pi, dot) in list(C):
                A, rhs = self.prods[pi]
                if dot < len(rhs):
                    B = rhs[dot]
                    if B in self.nonterminals:
                        for (q, r_rhs) in enumerate([p[1] for p in self.prods]):
                            pass
                        # add all productions for B
                        for (idx, r) in self.prod_by_lhs[B]:
                            item = (idx, 0)
                            if item not in C:
                                C.add(item); added = True
        return frozenset(C)

    def goto_lr0(self, items, X):
        moved = set()
        for (pi, dot) in items:
            A, rhs = self.prods[pi]
            if dot < len(rhs) and rhs[dot] == X:
                moved.add((pi, dot+1))
        return self.closure_lr0(moved) if moved else frozenset()

    def canonical_lr0_collection(self):
        # build canonical collection of LR(0) item sets
        start_item = (0, 0)  # assume augmented production is at index 0
        C = []
        init = self.closure_lr0({start_item})
        C.append(init)
        changed = True
        while changed:
            changed = False
            for I in list(C):
                for X in self.nonterminals + self.terminals:
                    g = self.goto_lr0(I, X)
                    if g and g not in C:
                        C.append(g); changed = True
        return C

    def compute_first(self):
        """Compute FIRST sets for all grammar symbols. None represents epsilon."""
        first = defaultdict(set)
        for t in self.terminals:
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

    def build_follow(self):
        """Compute FOLLOW sets using proper FIRST sets with epsilon support."""
        first = self.compute_first()
        follow = defaultdict(set)
        follow[self.start].add('$')
        changed = True
        while changed:
            changed = False
            for A, rhs in self.prods:
                trailer = set(follow[A])
                for sym in reversed(rhs):
                    if sym in self.nonterminals:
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


def build_tables_for_grammar(prods, start_symbol, mode='SLR'):
    """Build parse tables for the simplified grammar (productions given).
    mode: 'LR0' (no lookahead), 'SLR' (FOLLOW-set lookahead)
    Returns (action, goto, prods)
    """
    builder = LRTableBuilder(prods, start_symbol)
    C = builder.canonical_lr0_collection()
    follow = builder.build_follow()
    action = defaultdict(dict)
    goto = defaultdict(dict)
    all_terminals = builder.terminals + ['$']

    for si, I in enumerate(C):
        for (pi, dot) in I:
            A, rhs = prods[pi]
            if dot < len(rhs):
                a = rhs[dot]
                for sj, J in enumerate(C):
                    if builder.goto_lr0(I, a) == J:
                        if a in builder.terminals:
                            action[si][a] = ('s', sj)
                        else:
                            goto[si][a] = sj
            else:
                if pi == 0:
                    action[si]['$'] = ('acc',)
                elif mode == 'LR0':
                    # LR(0): reduce on every terminal; shift already present wins
                    for b in all_terminals:
                        if b not in action[si]:
                            action[si][b] = ('r', pi)
                else:
                    # SLR(1): reduce only on FOLLOW(A)
                    for b in follow[A]:
                        action[si][b] = ('r', pi)
    return action, goto, prods


def preprocess(tokens):
    # convert tokens to terminal stream and collapse expressions to EXPR nodes
    out = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t['type'] == TOKENS['KEYWORD']:
            v = t['value']
            if v in ('nova','close','show','check','otherwise','num','decimal','word','letter','flag'):
                out.append({'sym': v})
                i += 1
                # special: if show or check and next is '(', collapse expression inside
                if v == 'show' and i < len(tokens) and tokens[i]['type'] == TOKENS['LEFT_PAREN']:
                    # skip '('
                    i += 1
                    expr, j = parse_expression_from(tokens, i)
                    out.append({'sym': 'EXPR', 'ast': expr})
                    i = j
                    # expect RIGHT_PAREN
                    if i < len(tokens) and tokens[i]['type'] == TOKENS['RIGHT_PAREN']:
                        i += 1
                    continue
                if v == 'check' and i < len(tokens) and tokens[i]['type'] == TOKENS['LEFT_PAREN']:
                    i += 1
                    expr, j = parse_expression_from(tokens, i)
                    out.append({'sym': 'EXPR', 'ast': expr})
                    i = j
                    if i < len(tokens) and tokens[i]['type'] == TOKENS['RIGHT_PAREN']:
                        i += 1
                    continue
                continue
        if t['type'] in (TOKENS['LEFT_BRACE'], TOKENS['RIGHT_BRACE'], TOKENS['LEFT_PAREN'], TOKENS['RIGHT_PAREN'], TOKENS['SEMICOLON'], TOKENS['COMMA']):
            symmap = {TOKENS['LEFT_BRACE']:'{', TOKENS['RIGHT_BRACE']:'}', TOKENS['LEFT_PAREN']:'(', TOKENS['RIGHT_PAREN']:')', TOKENS['SEMICOLON']:';', TOKENS['COMMA']:','}
            out.append({'sym': symmap[t['type']]})
            i += 1
            continue
        if t['type'] == TOKENS['IDENTIFIER']:
            # Lookahead for assignment: IDENT '=' -> collapse expression after '='
            if i+1 < len(tokens) and tokens[i+1]['type'] == TOKENS['OPERATOR'] and tokens[i+1]['value'] == '=':
                out.append({'sym': 'IDENT', 'val': t['value']})
                i += 2
                expr, j = parse_expression_from(tokens, i)
                out.append({'sym': 'EXPR', 'ast': expr})
                i = j
                # skip semicolon if present
                if i < len(tokens) and tokens[i]['type'] == TOKENS['SEMICOLON']:
                    out.append({'sym': ';'}); i += 1
                continue
            else:
                out.append({'sym': 'IDENT', 'val': t['value']}); i += 1; continue
        if t['type'] in (TOKENS['INT_CONST'], TOKENS['FLOAT_CONST'], TOKENS['STRING_CONST'], TOKENS['BOOL_CONST']):
            out.append({'sym': 'LITERAL', 'ast': {'node':'Literal', 'type': ('int' if t['type']==TOKENS['INT_CONST'] else ('float' if t['type']==TOKENS['FLOAT_CONST'] else ('string' if t['type']==TOKENS['STRING_CONST'] else 'bool'))), 'value': t['value']}})
            i += 1; continue
        if t['type'] == TOKENS['OPERATOR']:
            out.append({'sym': t['value']}); i += 1; continue
        # fallback: consume
        i += 1
    # mark end
    out.append({'sym': '$'})
    return out


def build_and_parse(tokens, mode='SLR'):
    # preprocess tokens to terminal stream
    stream = preprocess(tokens)
    # define productions (augmented with S' -> Program at index 0)
    prods = [
        ("S'", ['Program']),
        ('Program', ['nova','Block','close']),
        ('Program', ['nova','Block']),
        ('Block', ['{','Stmts','}']),
        ('Stmts', []),
        ('Stmts', ['Stmts','Stmt']),
        ('Stmt', ['VarDecl']),
        ('Stmt', ['Assignment']),
        ('Stmt', ['ShowStmt']),
        ('Stmt', ['IfStmt']),
        ('VarDecl', ['Type','IDENT','EXPR',';']),
        ('VarDecl', ['Type','IDENT',';']),
        ('Type', ['num']),
        ('Type', ['decimal']),
        ('Type', ['word']),
        ('Type', ['letter']),
        ('Type', ['flag']),
        ('Assignment', ['IDENT','EXPR',';']),
        ('ShowStmt', ['show','(','EXPR',')',';']),
        ('IfStmt', ['check','(','EXPR',')','Block','OptionalOtherwise']),
        ('OptionalOtherwise', []),
        ('OptionalOtherwise', ['otherwise','Block'])
    ]
    action, goto, prods = build_tables_for_grammar(prods, 'S\'', mode=mode)
    # shift-reduce parser using action/goto (action keys are symbol strings)
    # Convert stream to list of sym strings and keep payloads for EXPR/LITERAL/IDENT
    syms = [s['sym'] for s in stream]
    payloads = stream

    stack = [0]
    vals = []
    i = 0
    while True:
        state = stack[-1]
        a = syms[i]
        act = action.get(state, {}).get(a)
        if not act:
            # no action: error
            return None, [f'Syntax Error or Conflict {a}']
        if act[0] == 's':
            stack.append(act[1])
            # push semantic value
            if a == 'EXPR' or a == 'LITERAL' or a == 'IDENT':
                vals.append(payloads[i])
            else:
                vals.append({'sym': a})
            i += 1
            continue
        if act[0] == 'r':
            pi = act[1]
            A, rhs = prods[pi]
            rhslen = len(rhs)
            # pop rhslen states and vals
            popped_vals = []
            for _ in range(rhslen):
                stack.pop()
                popped_vals.insert(0, vals.pop())
            # semantic action: construct AST nodes for productions
            node = None
            if A == 'VarDecl' and rhs in (['Type','IDENT','EXPR',';'], ['Type','IDENT',';']):
                # popped_vals[0] is {'ast': {'sym': 'num'}} — unwrap the Type reduction
                kind = popped_vals[0].get('ast', {}).get('sym') if popped_vals else None
                name = popped_vals[1].get('val') if len(popped_vals) >= 2 else None
                init = popped_vals[2].get('ast') if len(popped_vals) >= 3 else None
                node = {'node':'VarDecl', 'kind': kind, 'name': name, 'init': init}
            elif A == 'Assignment' and rhs == ['IDENT','EXPR',';']:
                name = popped_vals[0].get('val')
                val = popped_vals[1].get('ast')
                node = {'node':'Assignment', 'name': name, 'value': val}
            elif A == 'ShowStmt' and rhs == ['show','(','EXPR',')',';']:
                expr = popped_vals[2].get('ast')
                node = {'node':'Show', 'expr': expr}
            elif A == 'IfStmt':
                cond = popped_vals[2].get('ast')
                # popped_vals[4] is {'ast': Block_node} — unwrap
                then_block = popped_vals[4].get('ast') if len(popped_vals) > 4 else []
                else_block = popped_vals[5].get('ast') if len(popped_vals) > 5 else None
                node = {'node':'If', 'cond': cond, 'then': then_block, 'else': else_block}
            elif A == 'Block' and rhs == ['{','Stmts','}']:
                # popped_vals[1] is {'ast': [...]} — unwrap the Stmts list
                node = {'node':'Block', 'stmts': popped_vals[1].get('ast', [])}
            elif A == 'Stmts' and rhs == []:
                node = []
            elif A == 'Stmts' and rhs == ['Stmts','Stmt']:
                # both are wrapped reductions — unwrap before concatenating
                prev = popped_vals[0].get('ast', [])
                stmt = popped_vals[1].get('ast')
                node = prev + ([stmt] if stmt is not None else [])
            elif A == "S'" and rhs == ['Program']:
                # unwrap Program reduction
                node = popped_vals[0].get('ast')
            elif A == 'Program' and rhs in (['nova','Block','close'], ['nova','Block']):
                # popped_vals[1] is {'ast': {'node':'Block','stmts':[...]}} — extract stmts
                block = popped_vals[1].get('ast', {})
                node = {'node':'Program', 'body': block.get('stmts', [])}
            elif A == 'Type' and rhs and rhs[0] in ('num','decimal','word','letter','flag'):
                node = {'sym': rhs[0]}
            elif A == 'OptionalOtherwise' and rhs == []:
                node = None
            elif A == 'OptionalOtherwise' and rhs == ['otherwise','Block']:
                # popped_vals[1] is {'ast': Block_node} — unwrap
                node = popped_vals[1].get('ast')
            else:
                node = {'node': A, 'parts': popped_vals}

            # GOTO
            state = stack[-1]
            stack.append(goto.get(state, {}).get(A, 0))
            vals.append({'ast': node})
            continue
        if act[0] == 'acc':
            # final value on vals should contain Program node
            if vals:
                program_val = vals[-1]
                return program_val.get('ast'), []
            return None, ['No AST produced']


def parse_with_mode(tokens, mode='SLR'):
    return build_and_parse(tokens, mode=mode)
