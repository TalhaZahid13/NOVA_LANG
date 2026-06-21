# semantic.py — NovaLang Semantic Analyzer
#
# Checks:
#   - Undeclared variable use
#   - Duplicate declarations in same scope
#   - Type mismatch in assignment and operations
#   - Function declaration / call argument count mismatch
#   - Return type consistency
#   - stop/skip only inside loops
#   - send only inside task

from tokens import TYPE_KEYWORDS

TYPE_MAP = {
    'num':     'int',
    'decimal': 'float',
    'word':    'string',
    'letter':  'char',
    'flag':    'bool',
}


def _fmt(node):
    """Display-friendly value string for a node."""
    if node is None:
        return '—'
    n = node.get('node')
    if n == 'Literal':
        v = node.get('value')
        if node.get('type') == 'string':
            return f'"{v}"'
        if node.get('type') == 'bool':
            return 'yes' if v else 'no'
        return str(v)
    if n == 'Identifier':
        return node.get('name', '?')
    if n == 'BinaryOp':
        return f'{_fmt(node.get("left"))} {node.get("op")} {_fmt(node.get("right"))}'
    if n == 'UnaryOp':
        return f'{node.get("op")}{_fmt(node.get("operand"))}'
    if n == 'Call':
        args = ', '.join(_fmt(a) for a in node.get('args', []))
        return f'{node.get("func")}({args})'
    return '...'


class Analyzer:
    def __init__(self):
        self.symbol_table = {}   # name -> entry dict
        self.func_table   = {}   # name -> {params, return_type}
        self.errors       = []
        self._scope_stack = [{}] # stack of name->type dicts
        self._loop_depth  = 0
        self._in_func     = None # current function name or None

    # ── Scope helpers ─────────────────────────────────────────────────────────

    def _push_scope(self):
        self._scope_stack.append({})

    def _pop_scope(self):
        self._scope_stack.pop()

    def _scope_name(self):
        if self._in_func:
            return self._in_func
        return 'global'

    def _lookup(self, name):
        for scope in reversed(self._scope_stack):
            if name in scope:
                return scope[name]
        return None

    def _declare(self, name, vtype, kind, value_str, line=None):
        current = self._scope_stack[-1]
        if name in current:
            self.errors.append(
                f'Duplicate declaration of "{name}"'
                + (f' at line {line}' if line else ''))
            return
        current[name] = vtype
        key = f'{self._scope_name()}::{name}'
        self.symbol_table[key] = {
            'name':  name,
            'kind':  kind,
            'type':  vtype,
            'value': value_str,
            'scope': self._scope_name(),
            'line':  line or '—',
        }

    # ── Type inference ─────────────────────────────────────────────────────────

    def _expr_type(self, node):
        if node is None:
            return None
        n = node.get('node')

        if n == 'Literal':
            return node.get('type')  # 'int', 'float', 'string', 'char', 'bool'

        if n == 'Identifier':
            name = node.get('name')
            t = self._lookup(name)
            if t is None:
                self.errors.append(
                    f'Undeclared identifier "{name}"'
                    + (f' at line {node.get("line")}' if node.get('line') else ''))
            return t

        if n == 'BinaryOp':
            op    = node.get('op')
            ltype = self._expr_type(node.get('left'))
            rtype = self._expr_type(node.get('right'))

            if op in ('+', '-', '*', '/', '%'):
                if ltype in ('int', 'float') and rtype in ('int', 'float'):
                    return 'float' if 'float' in (ltype, rtype) else 'int'
                if op == '+' and ltype == 'string' and rtype == 'string':
                    return 'string'
                self.errors.append(
                    f'Arithmetic operator "{op}" applied to incompatible types'
                    f' ({ltype}, {rtype})')
                return None

            if op in ('==', '!=', '>', '<', '>=', '<='):
                return 'bool'

            if op in ('&&', '||'):
                if ltype == 'bool' and rtype == 'bool':
                    return 'bool'
                self.errors.append(
                    f'Logical operator "{op}" requires boolean operands,'
                    f' got ({ltype}, {rtype})')
                return 'bool'

        if n == 'UnaryOp':
            op = node.get('op')
            t  = self._expr_type(node.get('operand'))
            if op == '!' and t != 'bool':
                self.errors.append(f'"!" operator requires a boolean operand, got {t}')
            if op == '-' and t not in ('int', 'float'):
                self.errors.append(f'Unary "-" requires a numeric operand, got {t}')
            return t

        if n == 'PostfixOp':
            t = self._expr_type(node.get('operand'))
            if t not in ('int', 'float'):
                self.errors.append(
                    f'Postfix "{node.get("op")}" requires a numeric operand, got {t}')
            return t

        if n == 'Call':
            fname = node.get('func')
            if fname not in self.func_table:
                self.errors.append(f'Undeclared function "{fname}"')
                return None
            finfo   = self.func_table[fname]
            params  = finfo.get('params', [])
            args    = node.get('args', [])
            if len(args) != len(params):
                self.errors.append(
                    f'Function "{fname}" expects {len(params)} argument(s),'
                    f' got {len(args)}')
            for i, (arg, param) in enumerate(zip(args, params)):
                atype = self._expr_type(arg)
                ptype = param.get('type')
                if atype and ptype and atype != ptype:
                    if not (atype == 'int' and ptype == 'float'):
                        self.errors.append(
                            f'Argument {i+1} of "{fname}": expected {ptype}, got {atype}')
            return finfo.get('return_type')

        return None

    # ── Statement analysis ─────────────────────────────────────────────────────

    def _check_stmt(self, stmt):
        n = stmt.get('node')
        ln = stmt.get('line')

        if n == 'VarDecl':
            kind   = stmt.get('kind')
            name   = stmt.get('name')
            vtype  = TYPE_MAP.get(kind, 'unknown')
            init   = stmt.get('init')
            valstr = _fmt(init)

            self._declare(name, vtype, kind, valstr, ln)

            if init:
                it = self._expr_type(init)
                if it and vtype and it != vtype:
                    if not (it == 'int' and vtype == 'float'):
                        self.errors.append(
                            f'Type mismatch: cannot assign {it} to {vtype}'
                            f' for variable "{name}"'
                            + (f' at line {ln}' if ln else ''))

        elif n == 'Assignment':
            name  = stmt.get('name')
            vtype = self._lookup(name)
            if vtype is None:
                self.errors.append(
                    f'Assignment to undeclared variable "{name}"'
                    + (f' at line {ln}' if ln else ''))
            else:
                it = self._expr_type(stmt.get('value'))
                if it and vtype and it != vtype:
                    if not (it == 'int' and vtype == 'float'):
                        self.errors.append(
                            f'Type mismatch: cannot assign {it} to {vtype}'
                            f' for variable "{name}"'
                            + (f' at line {ln}' if ln else ''))
                # update stored value display
                key = f'{self._scope_name()}::{name}'
                if key in self.symbol_table:
                    self.symbol_table[key]['value'] = _fmt(stmt.get('value'))

        elif n == 'Increment':
            name  = stmt.get('name')
            vtype = self._lookup(name)
            if vtype is None:
                self.errors.append(
                    f'Undeclared variable "{name}" in increment/decrement'
                    + (f' at line {ln}' if ln else ''))
            elif vtype not in ('int', 'float'):
                self.errors.append(
                    f'Increment/decrement applied to non-numeric variable "{name}"')

        elif n == 'If':
            ct = self._expr_type(stmt.get('cond'))
            if ct != 'bool':
                self.errors.append(
                    f'"check" condition must be boolean, got {ct}'
                    + (f' at line {ln}' if ln else ''))
            self._push_scope()
            for s in stmt.get('then', []):
                self._check_stmt(s)
            self._pop_scope()
            if stmt.get('else'):
                self._push_scope()
                for s in stmt['else']:
                    self._check_stmt(s)
                self._pop_scope()

        elif n == 'While':
            ct = self._expr_type(stmt.get('cond'))
            if ct != 'bool':
                self.errors.append(
                    f'"repeat" condition must be boolean, got {ct}'
                    + (f' at line {ln}' if ln else ''))
            self._loop_depth += 1
            self._push_scope()
            for s in stmt.get('body', []):
                self._check_stmt(s)
            self._pop_scope()
            self._loop_depth -= 1

        elif n == 'For':
            self._push_scope()
            if stmt.get('init'):
                self._check_stmt(stmt['init'])
            if stmt.get('cond'):
                ct = self._expr_type(stmt['cond'])
                if ct != 'bool':
                    self.errors.append(
                        f'"cycle" condition must be boolean, got {ct}'
                        + (f' at line {ln}' if ln else ''))
            if stmt.get('update'):
                self._check_stmt(stmt['update'])
            self._loop_depth += 1
            for s in stmt.get('body', []):
                self._check_stmt(s)
            self._loop_depth -= 1
            self._pop_scope()

        elif n == 'Show':
            self._expr_type(stmt.get('expr'))

        elif n == 'Take':
            name = stmt.get('name')
            if self._lookup(name) is None:
                self.errors.append(
                    f'Undeclared variable "{name}" in take statement'
                    + (f' at line {ln}' if ln else ''))

        elif n == 'Return':
            if self._in_func is None:
                self.errors.append(
                    '"send" used outside of a task (function)'
                    + (f' at line {ln}' if ln else ''))
            if stmt.get('value'):
                self._expr_type(stmt['value'])

        elif n == 'Break':
            if self._loop_depth == 0:
                self.errors.append(
                    '"stop" used outside of a loop'
                    + (f' at line {ln}' if ln else ''))

        elif n == 'Continue':
            if self._loop_depth == 0:
                self.errors.append(
                    '"skip" used outside of a loop'
                    + (f' at line {ln}' if ln else ''))

        elif n == 'FuncDecl':
            fname  = stmt.get('name')
            params = stmt.get('params', [])
            typed_params = [{
                'name': p['name'],
                'type': TYPE_MAP.get(p['kind'], 'unknown'),
                'kind': p['kind'],
            } for p in params]

            self.func_table[fname] = {
                'params':      typed_params,
                'return_type': None,  # inferred on first send
            }

            # Register function as a global symbol
            param_str = ', '.join(f'{p["kind"]} {p["name"]}' for p in params)
            key = f'global::{fname}'
            self.symbol_table[key] = {
                'name':  fname,
                'kind':  'task',
                'type':  'function',
                'value': f'({param_str})',
                'scope': 'global',
                'line':  ln or '—',
            }

            # Analyze body in new scope
            self._push_scope()
            prev_func = self._in_func
            self._in_func = fname

            for p in typed_params:
                self._scope_stack[-1][p['name']] = p['type']
                pkey = f'{fname}::{p["name"]}'
                self.symbol_table[pkey] = {
                    'name':  p['name'],
                    'kind':  p['kind'],
                    'type':  p['type'],
                    'value': 'param',
                    'scope': fname,
                    'line':  '—',
                }

            for s in stmt.get('body', []):
                self._check_stmt(s)

            self._in_func = prev_func
            self._pop_scope()

        elif n == 'ExprStmt':
            self._expr_type(stmt.get('expr'))


# ── SDD / Type-check / Scope helpers ─────────────────────────────────────────

_TYPE_LABEL = {
    'num':'integer','decimal':'float','word':'string',
    'letter':'char','flag':'boolean',
    'int':'integer','float':'float','string':'string',
    'char':'char','bool':'boolean',
}

# ── NovaLang Grammar + SDD Schema (static, grammar-derived) ──────────────────
# Each entry: production + list of semantic rules (attribute equations).
# These are the SDD rules used for TAC translation (translation scheme).
NOVA_SDD_SCHEMA = [
    {
        'prod_idx': 1,
        'production': "Program -> nova Block close",
        'lhs': 'Program',
        'rules': [
            {'attribute':'Program.code',    'kind':'synthesized',
             'equation':'Program.code = Block.code'},
        ]
    },
    {
        'prod_idx': 2,
        'production': "Block -> { Stmts }",
        'lhs': 'Block',
        'rules': [
            {'attribute':'Stmts.env',       'kind':'inherited',
             'equation':'Stmts.env <-- Block.env'},
            {'attribute':'Block.code',      'kind':'synthesized',
             'equation':'Block.code = Stmts.code'},
            {'attribute':'Block.env_out',   'kind':'synthesized',
             'equation':'Block.env_out = Stmts.env_out'},
        ]
    },
    {
        'prod_idx': 3,
        'production': "Stmts -> (empty)",
        'lhs': 'Stmts',
        'rules': [
            {'attribute':'Stmts.code',      'kind':'synthesized',
             'equation':'Stmts.code = ""'},
            {'attribute':'Stmts.env_out',   'kind':'synthesized',
             'equation':'Stmts.env_out = Stmts.env_in'},
        ]
    },
    {
        'prod_idx': 4,
        'production': "Stmts -> Stmts Stmt",
        'lhs': 'Stmts',
        'rules': [
            {'attribute':'Stmt.env',        'kind':'inherited',
             'equation':'Stmt.env <-- Stmts1.env_out'},
            {'attribute':'Stmts.code',      'kind':'synthesized',
             'equation':'Stmts.code = Stmts1.code || Stmt.code'},
            {'attribute':'Stmts.env_out',   'kind':'synthesized',
             'equation':'Stmts.env_out = Stmt.env_out'},
        ]
    },
    {
        'prod_idx': 5,
        'production': "VarDecl -> Type IDENT EXPR ;",
        'lhs': 'VarDecl',
        'rules': [
            {'attribute':'IDENT.lexeme',    'kind':'terminal',
             'equation':'IDENT.lexeme = token.value'},
            {'attribute':'EXPR.type_ctx',   'kind':'inherited',
             'equation':'EXPR.type_ctx <-- Type.type'},
            {'attribute':'VarDecl.type',    'kind':'synthesized',
             'equation':'VarDecl.type = Type.type'},
            {'attribute':'VarDecl.place',   'kind':'synthesized',
             'equation':'VarDecl.place = IDENT.lexeme'},
            {'attribute':'VarDecl.code',    'kind':'synthesized',
             'equation':'VarDecl.code = EXPR.code || emit(IDENT = EXPR.place)'},
            {'attribute':'VarDecl.env_out', 'kind':'synthesized',
             'equation':'VarDecl.env_out = env_in U {IDENT -> (Type.type, EXPR.place)}'},
        ]
    },
    {
        'prod_idx': 6,
        'production': "VarDecl -> Type IDENT ;",
        'lhs': 'VarDecl',
        'rules': [
            {'attribute':'IDENT.lexeme',    'kind':'terminal',
             'equation':'IDENT.lexeme = token.value'},
            {'attribute':'VarDecl.type',    'kind':'synthesized',
             'equation':'VarDecl.type = Type.type'},
            {'attribute':'VarDecl.place',   'kind':'synthesized',
             'equation':'VarDecl.place = IDENT.lexeme'},
            {'attribute':'VarDecl.code',    'kind':'synthesized',
             'equation':'VarDecl.code = emit(IDENT = 0)'},
            {'attribute':'VarDecl.env_out', 'kind':'synthesized',
             'equation':'VarDecl.env_out = env_in U {IDENT -> (Type.type, 0)}'},
        ]
    },
    {
        'prod_idx': 7,
        'production': "Type -> num",
        'lhs': 'Type',
        'rules': [
            {'attribute':'Type.type', 'kind':'synthesized', 'equation':'Type.type = integer'},
        ]
    },
    {
        'prod_idx': 8,
        'production': "Type -> decimal",
        'lhs': 'Type',
        'rules': [
            {'attribute':'Type.type', 'kind':'synthesized', 'equation':'Type.type = float'},
        ]
    },
    {
        'prod_idx': 9,
        'production': "Type -> word",
        'lhs': 'Type',
        'rules': [
            {'attribute':'Type.type', 'kind':'synthesized', 'equation':'Type.type = string'},
        ]
    },
    {
        'prod_idx': 10,
        'production': "Type -> letter",
        'lhs': 'Type',
        'rules': [
            {'attribute':'Type.type', 'kind':'synthesized', 'equation':'Type.type = char'},
        ]
    },
    {
        'prod_idx': 11,
        'production': "Type -> flag",
        'lhs': 'Type',
        'rules': [
            {'attribute':'Type.type', 'kind':'synthesized', 'equation':'Type.type = boolean'},
        ]
    },
    {
        'prod_idx': 12,
        'production': "Assignment -> IDENT EXPR ;",
        'lhs': 'Assignment',
        'rules': [
            {'attribute':'IDENT.lexeme',        'kind':'terminal',
             'equation':'IDENT.lexeme = token.value'},
            {'attribute':'Assignment.place',    'kind':'terminal',
             'equation':'Assignment.place = IDENT.lexeme'},
            {'attribute':'Assignment.code',     'kind':'synthesized',
             'equation':'Assignment.code = EXPR.code || emit(IDENT = EXPR.place)'},
        ]
    },
    {
        'prod_idx': 13,
        'production': "ShowStmt -> show EXPR ;",
        'lhs': 'ShowStmt',
        'rules': [
            {'attribute':'ShowStmt.code', 'kind':'synthesized',
             'equation':'ShowStmt.code = EXPR.code || emit(print EXPR.place)'},
        ]
    },
    {
        'prod_idx': 14,
        'production': "IfStmt -> check EXPR Block OptionalOtherwise",
        'lhs': 'IfStmt',
        'rules': [
            {'attribute':'L_else',              'kind':'synthesized',
             'equation':'L_else = newlabel()'},
            {'attribute':'L_end',               'kind':'synthesized',
             'equation':'L_end = newlabel()'},
            {'attribute':'EXPR.false_label',    'kind':'inherited',
             'equation':'EXPR.false_label <-- L_else'},
            {'attribute':'IfStmt.code',         'kind':'synthesized',
             'equation':'IfStmt.code = EXPR.code || emit(if_false EXPR.place goto L_else) || Block.code || emit(goto L_end) || emit(L_else:) || OptOther.code || emit(L_end:)'},
        ]
    },
    {
        'prod_idx': 15,
        'production': "OptionalOtherwise -> (empty)",
        'lhs': 'OptionalOtherwise',
        'rules': [
            {'attribute':'OptionalOtherwise.code', 'kind':'synthesized',
             'equation':'OptionalOtherwise.code = ""'},
        ]
    },
    {
        'prod_idx': 16,
        'production': "OptionalOtherwise -> otherwise Block",
        'lhs': 'OptionalOtherwise',
        'rules': [
            {'attribute':'OptionalOtherwise.code', 'kind':'synthesized',
             'equation':'OptionalOtherwise.code = Block.code'},
        ]
    },
    {
        'prod_idx': 17,
        'production': "EXPR -> EXPR op EXPR",
        'lhs': 'EXPR',
        'rules': [
            {'attribute':'t',           'kind':'synthesized', 'equation':'t = newtemp()'},
            {'attribute':'EXPR.place',  'kind':'synthesized', 'equation':'EXPR.place = t'},
            {'attribute':'EXPR.type',   'kind':'synthesized',
             'equation':'EXPR.type = resultType(op, E1.type, E2.type)'},
            {'attribute':'EXPR.code',   'kind':'synthesized',
             'equation':'EXPR.code = E1.code || E2.code || emit(t = E1.place op E2.place)'},
        ]
    },
    {
        'prod_idx': 18,
        'production': "EXPR -> op EXPR",
        'lhs': 'EXPR',
        'rules': [
            {'attribute':'t',           'kind':'synthesized', 'equation':'t = newtemp()'},
            {'attribute':'EXPR.place',  'kind':'synthesized', 'equation':'EXPR.place = t'},
            {'attribute':'EXPR.code',   'kind':'synthesized',
             'equation':'EXPR.code = E1.code || emit(t = op E1.place)'},
        ]
    },
    {
        'prod_idx': 19,
        'production': "EXPR -> identifier",
        'lhs': 'EXPR',
        'rules': [
            {'attribute':'EXPR.place', 'kind':'terminal',
             'equation':'EXPR.place = identifier.name'},
            {'attribute':'EXPR.type',  'kind':'synthesized',
             'equation':'EXPR.type = lookup(identifier.name).type'},
            {'attribute':'EXPR.code',  'kind':'synthesized',
             'equation':'EXPR.code = ""  (no TAC needed)'},
        ]
    },
    {
        'prod_idx': 20,
        'production': "EXPR -> literal",
        'lhs': 'EXPR',
        'rules': [
            {'attribute':'EXPR.place', 'kind':'terminal',
             'equation':'EXPR.place = literal.value'},
            {'attribute':'EXPR.type',  'kind':'synthesized',
             'equation':'EXPR.type = typeof(literal)'},
            {'attribute':'EXPR.code',  'kind':'synthesized',
             'equation':'EXPR.code = ""  (no TAC needed)'},
        ]
    },
    {
        'prod_idx': 21,
        'production': "EXPR -> IDENT ( ArgList )",
        'lhs': 'EXPR',
        'rules': [
            {'attribute':'t',          'kind':'synthesized', 'equation':'t = newtemp()'},
            {'attribute':'EXPR.place', 'kind':'synthesized', 'equation':'EXPR.place = t'},
            {'attribute':'EXPR.code',  'kind':'synthesized',
             'equation':'EXPR.code = ArgList.code || emit(param args) || emit(t = call IDENT, n)'},
        ]
    },
    {
        'prod_idx': 22,
        'production': "WhileStmt -> repeat EXPR Block",
        'lhs': 'WhileStmt',
        'rules': [
            {'attribute':'L_start',       'kind':'synthesized', 'equation':'L_start = newlabel()'},
            {'attribute':'L_end',         'kind':'synthesized', 'equation':'L_end = newlabel()'},
            {'attribute':'WhileStmt.code','kind':'synthesized',
             'equation':'WhileStmt.code = emit(L_start:) || EXPR.code || emit(if_false EXPR.place goto L_end) || Body.code || emit(goto L_start) || emit(L_end:)'},
        ]
    },
    {
        'prod_idx': 23,
        'production': "FuncDecl -> task IDENT ( Params ) Block",
        'lhs': 'FuncDecl',
        'rules': [
            {'attribute':'FuncDecl.name', 'kind':'terminal',
             'equation':'FuncDecl.name = IDENT.lexeme'},
            {'attribute':'FuncDecl.code', 'kind':'synthesized',
             'equation':'FuncDecl.code = emit(func IDENT(Params):) || Block.code || emit(endfunc)'},
        ]
    },
    {
        'prod_idx': 24,
        'production': "ReturnStmt -> send EXPR ;",
        'lhs': 'ReturnStmt',
        'rules': [
            {'attribute':'ReturnStmt.code', 'kind':'synthesized',
             'equation':'ReturnStmt.code = EXPR.code || emit(return EXPR.place)'},
        ]
    },
]


def _sdd_walk(node, table, scope='global', _tc=None):
    """Walk AST and collect SDD evaluation rows tied to grammar productions.

    Returns (type_str, place_str) for expression nodes so parent nodes can use
    the actual computed place (e.g. the temp name 't1') rather than a placeholder.
    Returns (None, None) for statement nodes.
    """
    if _tc is None:
        _tc = [0]   # shared mutable temp counter
    if not node or not isinstance(node, dict):
        return None, None
    n = node.get('node')

    def newtemp():
        _tc[0] += 1
        return f't{_tc[0]}'

    def row(production, attribute, value, kind, equation):
        table.append({
            'node':       n or '?',
            'production': production,
            'attribute':  attribute,
            'value':      str(value),
            'kind':       kind,
            'rule':       equation,
        })

    if n == 'Program':
        row("Program -> nova Block close",
            'Program.code', 'Block.code', 'synthesized',
            'Program.code = Block.code')
        for s in node.get('body', []):
            _sdd_walk(s, table, scope, _tc)
        return None, None

    if n == 'VarDecl':
        kw    = node.get('kind', '?')
        nm    = node.get('name', '?')
        vtype = _TYPE_LABEL.get(kw, kw)
        init  = node.get('init')

        row(f"Type -> {kw}", 'Type.type', vtype, 'synthesized',
            f'Type.type = {vtype}')

        if init:
            prod = "VarDecl -> Type IDENT EXPR ;"
            row(prod, 'IDENT.lexeme',   nm,    'terminal',
                f'IDENT.lexeme = "{nm}"')
            row(prod, 'EXPR.type_ctx',  vtype, 'inherited',
                f'EXPR.type_ctx <-- Type.type  ({vtype})')
            _, ep = _sdd_walk(init, table, scope, _tc)
            ep = ep or '?'
            row(prod, 'VarDecl.type',    vtype,           'synthesized',
                f'VarDecl.type = Type.type  ({vtype})')
            row(prod, 'VarDecl.place',   nm,              'synthesized',
                f'VarDecl.place = IDENT.lexeme  ({nm})')
            row(prod, 'VarDecl.code',    f'{nm} = {ep}',  'synthesized',
                f'VarDecl.code = EXPR.code || emit({nm} = EXPR.place)')
            row(prod, 'VarDecl.env_out',
                f'env + {{{nm}: ({vtype}, {ep})}}', 'synthesized',
                'VarDecl.env_out = env_in U {IDENT -> (Type.type, EXPR.place)}')
        else:
            prod = "VarDecl -> Type IDENT ;"
            row(prod, 'IDENT.lexeme',   nm,    'terminal',
                f'IDENT.lexeme = "{nm}"')
            row(prod, 'VarDecl.type',   vtype, 'synthesized',
                f'VarDecl.type = Type.type  ({vtype})')
            row(prod, 'VarDecl.place',  nm,    'synthesized',
                f'VarDecl.place = IDENT.lexeme  ({nm})')
            row(prod, 'VarDecl.code',   f'{nm} = 0', 'synthesized',
                f'VarDecl.code = emit({nm} = 0)')
            row(prod, 'VarDecl.env_out',
                f'env + {{{nm}: ({vtype}, 0)}}', 'synthesized',
                'VarDecl.env_out = env_in U {IDENT -> (Type.type, 0)}')
        return vtype, nm

    if n == 'Assignment':
        nm   = node.get('name', '?')
        prod = "Assignment -> IDENT EXPR ;"
        row(prod, 'IDENT.lexeme',     nm, 'terminal',
            f'IDENT.lexeme = "{nm}"')
        _, ep = _sdd_walk(node.get('value'), table, scope, _tc)
        ep = ep or '?'
        row(prod, 'Assignment.place', nm,             'terminal',
            f'Assignment.place = IDENT.lexeme  ({nm})')
        row(prod, 'Assignment.code',  f'{nm} = {ep}', 'synthesized',
            f'Assignment.code = EXPR.code || emit({nm} = EXPR.place)')
        return None, None

    if n == 'Show':
        prod = "ShowStmt -> show EXPR ;"
        _, ep = _sdd_walk(node.get('expr'), table, scope, _tc)
        ep = ep or '?'
        row(prod, 'ShowStmt.code', f'print {ep}', 'synthesized',
            f'ShowStmt.code = EXPR.code || emit(print EXPR.place)')
        return None, None

    if n == 'BinaryOp':
        op              = node.get('op', '?')
        lt, lp          = _sdd_walk(node.get('left'),  table, scope, _tc)
        rt, rp          = _sdd_walk(node.get('right'), table, scope, _tc)
        lp, rp          = lp or '?', rp or '?'
        t               = newtemp()
        rtype           = 'bool' if op in ('==','!=','<','>','<=','>=','&&','||') \
                          else (lt or rt or '?')
        lbl             = _TYPE_LABEL.get(rtype, rtype)
        prod            = "EXPR -> EXPR op EXPR"
        row(prod, 't',          t,   'synthesized', 't = newtemp()')
        row(prod, 'EXPR.place', t,   'synthesized', f'EXPR.place = t  ({t})')
        row(prod, 'EXPR.type',  lbl, 'synthesized',
            f'EXPR.type = resultType({op}, E1.type, E2.type)  ({lbl})')
        row(prod, 'EXPR.code',  f'{t} = {lp} {op} {rp}', 'synthesized',
            f'EXPR.code = E1.code || E2.code || emit({t} = E1.place {op} E2.place)')
        return rtype, t

    if n == 'UnaryOp':
        op       = node.get('op', '?')
        it, ep   = _sdd_walk(node.get('operand'), table, scope, _tc)
        ep       = ep or '?'
        t        = newtemp()
        prod     = f"EXPR -> {op} EXPR"
        row(prod, 't',          t,               'synthesized', 't = newtemp()')
        row(prod, 'EXPR.place', t,               'synthesized', f'EXPR.place = t  ({t})')
        row(prod, 'EXPR.code',  f'{t} = {op}{ep}', 'synthesized',
            f'EXPR.code = EXPR1.code || emit({t} = {op} EXPR1.place)')
        return it, t

    if n == 'Literal':
        v    = node.get('value', '?')
        tp   = node.get('type', '?')
        lbl  = _TYPE_LABEL.get(tp, tp)
        pv   = (f'"{v}"' if tp == 'string'
                else ('true' if v is True else ('false' if v is False else str(v))))
        prod = "EXPR -> literal"
        row(prod, 'EXPR.place', pv,        'terminal',
            f'EXPR.place = literal.value  ({pv})')
        row(prod, 'EXPR.type',  lbl,       'synthesized',
            f'EXPR.type = typeof(literal)  ({lbl})')
        row(prod, 'EXPR.code',  '(empty)', 'synthesized',
            'EXPR.code = ""  (literal needs no TAC)')
        return tp, pv

    if n == 'Identifier':
        nm   = node.get('name', '?')
        prod = "EXPR -> identifier"
        row(prod, 'EXPR.place', nm,        'terminal',
            f'EXPR.place = identifier.name  ({nm})')
        row(prod, 'EXPR.type',  '?',       'synthesized',
            f'EXPR.type = lookup({nm}).type')
        row(prod, 'EXPR.code',  '(empty)', 'synthesized',
            'EXPR.code = ""  (identifier needs no TAC)')
        return None, nm

    if n == 'If':
        prod      = "IfStmt -> check EXPR Block OptionalOtherwise"
        _, ep     = _sdd_walk(node.get('cond'), table, scope, _tc)
        ep        = ep or '?'
        row(prod, 'L_else',           'Lnew',  'synthesized', 'L_else = newlabel()')
        row(prod, 'L_end',            'Lnew',  'synthesized', 'L_end = newlabel()')
        row(prod, 'EXPR.false_label', 'L_else','inherited',
            'EXPR.false_label <-- L_else')
        row(prod, 'code: if_false',   f'if_false {ep} goto L_else', 'synthesized',
            'emit(if_false EXPR.place goto L_else)')
        for s in node.get('then', []):
            _sdd_walk(s, table, scope, _tc)
        if node.get('else'):
            row(prod, 'code: goto',    'goto L_end', 'synthesized', 'emit(goto L_end)')
            row(prod, 'code: L_else:', 'L_else:',    'synthesized', 'emit(L_else:)')
            for s in node['else']:
                _sdd_walk(s, table, scope, _tc)
            row("OptionalOtherwise -> otherwise Block",
                'OptionalOtherwise.code', 'Block.code', 'synthesized',
                'OptionalOtherwise.code = Block.code')
        else:
            row("OptionalOtherwise -> (empty)",
                'OptionalOtherwise.code', '(empty)', 'synthesized',
                'OptionalOtherwise.code = ""')
        row(prod, 'code: L_end:', 'L_end:', 'synthesized', 'emit(L_end:)')
        row(prod, 'IfStmt.code',
            'EXPR.code || if_false ... || Block.code || L_end:', 'synthesized',
            'IfStmt.code = EXPR.code || emit(if_false) || Block.code || emit(L_end:)')
        return None, None

    if n == 'While':
        prod  = "WhileStmt -> repeat EXPR Block"
        _, ep = _sdd_walk(node.get('cond'), table, scope, _tc)
        ep    = ep or '?'
        row(prod, 'L_start',        'Lnew',                       'synthesized', 'L_start = newlabel()')
        row(prod, 'L_end',          'Lnew',                       'synthesized', 'L_end = newlabel()')
        row(prod, 'code: L_start:', 'L_start:',                   'synthesized', 'emit(L_start:)')
        row(prod, 'code: if_false', f'if_false {ep} goto L_end',  'synthesized',
            'emit(if_false EXPR.place goto L_end)')
        for s in node.get('body', []):
            _sdd_walk(s, table, scope, _tc)
        row(prod, 'code: goto',     'goto L_start',               'synthesized', 'emit(goto L_start)')
        row(prod, 'code: L_end:',   'L_end:',                     'synthesized', 'emit(L_end:)')
        row(prod, 'WhileStmt.code',
            'L_start: || EXPR.code || if_false || Body || goto L_start || L_end:',
            'synthesized',
            'WhileStmt.code = emit(L_start:) || EXPR.code || emit(if_false) || Body.code || emit(goto L_start) || emit(L_end:)')
        return None, None

    if n == 'For':
        prod = "ForStmt -> cycle ( Init ; Cond ; Update ) Block"
        if node.get('init'):   _sdd_walk(node['init'],   table, scope, _tc)
        if node.get('cond'):   _sdd_walk(node['cond'],   table, scope, _tc)
        if node.get('update'): _sdd_walk(node['update'], table, scope, _tc)
        for s in node.get('body', []):
            _sdd_walk(s, table, scope, _tc)
        row(prod, 'ForStmt.code',
            'Init || L: Cond || if_false || Body || Update || goto L',
            'synthesized',
            'ForStmt.code = Init.code || emit(L:) || Cond.code || emit(if_false) || Body.code || Update.code || emit(goto L)')
        return None, None

    if n == 'FuncDecl':
        nm     = node.get('name', '?')
        params = node.get('params', [])
        prod   = "FuncDecl -> task IDENT ( Params ) Block"
        row(prod, 'FuncDecl.name', nm, 'terminal',
            f'FuncDecl.name = IDENT.lexeme  ({nm})')
        for p in params:
            pt = _TYPE_LABEL.get(p.get('kind', '?'), p.get('kind', '?'))
            row(f"Param -> {p.get('kind','?')} IDENT",
                'Param.type', pt, 'inherited',
                f'Param.type <-- Type.type  ({pt})')
        row(prod, 'code: func_begin', f'func {nm}(...):', 'synthesized',
            f'emit(func {nm}(Params):)')
        for s in node.get('body', []):
            _sdd_walk(s, table, nm, _tc)
        row(prod, 'code: func_end', 'endfunc', 'synthesized', 'emit(endfunc)')
        row(prod, 'FuncDecl.code', f'func {nm}(...): ... endfunc', 'synthesized',
            'FuncDecl.code = emit(func IDENT(Params):) || Block.code || emit(endfunc)')
        return None, None

    if n == 'Return':
        prod = "ReturnStmt -> send EXPR ;"
        if node.get('value'):
            _, ep = _sdd_walk(node['value'], table, scope, _tc)
            ep = ep or '?'
            row(prod, 'ReturnStmt.code', f'return {ep}', 'synthesized',
                f'ReturnStmt.code = EXPR.code || emit(return EXPR.place)')
        else:
            row(prod, 'ReturnStmt.code', 'return', 'synthesized',
                'ReturnStmt.code = emit(return)')
        return None, None

    if n == 'Call':
        func = node.get('func', '?')
        args = node.get('args', [])
        prod = "EXPR -> IDENT ( ArgList )"
        for a in args:
            _sdd_walk(a, table, scope, _tc)
        t = newtemp()
        row(prod, 'EXPR.place', t, 'synthesized', f'EXPR.place = newtemp()  ({t})')
        row(prod, 'EXPR.code',  f'param args; {t} = call {func}, {len(args)}', 'synthesized',
            f'EXPR.code = args.code || emit(param ...) || emit({t} = call {func}, {len(args)})')
        return None, t

    if n == 'Increment':
        nm    = node.get('name', '?')
        op    = node.get('op', '++')
        prod  = "IncrDecl -> IDENT op ;"
        delta = '+ 1' if op == '++' else '- 1'
        row(prod, 'IDENT.lexeme',  nm, 'terminal', f'IDENT.lexeme = "{nm}"')
        row(prod, 'IncrDecl.code', f'{nm} = {nm} {delta}', 'synthesized',
            f'IncrDecl.code = emit({nm} = {nm} {delta})')
        return None, nm

    # Generic fallback — recurse children
    for key in ('value','expr','cond','operand','left','right','init'):
        if node.get(key):
            _sdd_walk(node[key], table, scope, _tc)
    for key in ('body','then','else','args'):
        for child in (node.get(key) or []):
            if isinstance(child, dict):
                _sdd_walk(child, table, scope, _tc)
    return None, None


def _type_check_walk(node, sym_table, checks, scope='global'):
    """Collect type-checking entries for every expression/statement."""
    if not node or not isinstance(node, dict):
        return None
    n = node.get('node')

    def lookup(name):
        for key in (f'{scope}::{name}', f'global::{name}'):
            if key in sym_table:
                return sym_table[key].get('type')
        return None

    if n == 'Literal':
        t = node.get('type','?')
        checks.append({'expr': str(node.get('value','?')),
                       'expected': '—', 'actual': _TYPE_LABEL.get(t,t),
                       'status': 'ok', 'note': 'Literal constant'})
        return t

    if n == 'Identifier':
        nm = node.get('name','?')
        t  = lookup(nm)
        checks.append({'expr': nm,
                       'expected': '—',
                       'actual': _TYPE_LABEL.get(t,t) if t else 'undeclared',
                       'status': 'ok' if t else 'error',
                       'note': 'Variable reference'})
        return t

    if n == 'BinaryOp':
        op = node.get('op','?')
        lt = _type_check_walk(node.get('left'),  sym_table, checks, scope)
        rt = _type_check_walk(node.get('right'), sym_table, checks, scope)
        result_t = 'bool' if op in ('==','!=','<','>','<=','>=','&&','||') \
                   else (lt or rt)
        compat = (lt == rt) or (lt in ('int','float') and rt in ('int','float'))
        checks.append({'expr': f'({_TYPE_LABEL.get(lt,lt or "?")} {op} {_TYPE_LABEL.get(rt,rt or "?")})',
                       'expected': 'compatible',
                       'actual': _TYPE_LABEL.get(result_t,result_t or '?'),
                       'status': 'ok' if compat else 'warning',
                       'note': f'Binary op result'})
        return result_t

    if n == 'VarDecl':
        kind  = node.get('kind','?')
        name  = node.get('name','?')
        vtype = TYPE_MAP.get(kind, kind)
        init  = node.get('init')
        if init:
            it = _type_check_walk(init, sym_table, checks, scope)
            compat = (it == vtype) or (it=='int' and vtype=='float')
            checks.append({'expr': f'{kind} {name} = ...',
                           'expected': _TYPE_LABEL.get(vtype,vtype),
                           'actual': _TYPE_LABEL.get(it,it or '?'),
                           'status': 'ok' if compat else 'error',
                           'note': 'Variable initializer type'})
        return vtype

    if n == 'Assignment':
        name  = node.get('name','?')
        vtype = lookup(name)
        it    = _type_check_walk(node.get('value'), sym_table, checks, scope)
        compat = (it == vtype) or (it=='int' and vtype=='float')
        checks.append({'expr': f'{name} = ...',
                       'expected': _TYPE_LABEL.get(vtype,vtype or '?'),
                       'actual': _TYPE_LABEL.get(it,it or '?'),
                       'status': 'ok' if compat else 'error',
                       'note': 'Assignment type match'})
        return None

    if n == 'If':
        ct = _type_check_walk(node.get('cond'), sym_table, checks, scope)
        checks.append({'expr': 'check(condition)',
                       'expected': 'boolean',
                       'actual': _TYPE_LABEL.get(ct,ct or '?'),
                       'status': 'ok' if ct=='bool' else 'error',
                       'note': 'If condition must be bool'})
        for s in node.get('then',[]): _type_check_walk(s, sym_table, checks, scope)
        for s in (node.get('else') or []): _type_check_walk(s, sym_table, checks, scope)
        return None

    # Recurse other nodes
    for key in ('cond','expr','value','operand','left','right','init','update'):
        if node.get(key):
            _type_check_walk(node[key], sym_table, checks, scope)
    for key in ('body','then','else','args'):
        for child in (node.get(key) or []):
            if isinstance(child, dict):
                fn = node.get('name') if n == 'FuncDecl' else scope
                _type_check_walk(child, sym_table, checks, fn)
    return None


def _scope_analysis(ast, sym_table):
    """Build scope hierarchy from symbol table."""
    scopes = {}
    for entry in sym_table.values():
        sc = entry.get('scope','global')
        if sc not in scopes:
            scopes[sc] = {'name': sc, 'variables': []}
        scopes[sc]['variables'].append({
            'name':  entry.get('name'),
            'type':  _TYPE_LABEL.get(entry.get('type','?'), entry.get('type','?')),
            'kind':  entry.get('kind'),
            'value': entry.get('value','—'),
            'line':  entry.get('line','—'),
        })
    return list(scopes.values())


# ── Public API ────────────────────────────────────────────────────────────────

def analyze(ast):
    """Run semantic analysis on a NovaLang AST."""
    a = Analyzer()

    if not ast or ast.get('node') != 'Program':
        return {'symbols': [], 'errors': ['Invalid or missing AST'],
                'sdd': [], 'type_checks': [], 'scopes': []}

    # First pass: collect top-level function declarations
    for s in ast.get('body', []):
        if s.get('node') == 'FuncDecl':
            fname  = s.get('name')
            params = s.get('params', [])
            a.func_table[fname] = {
                'params': [{
                    'name': p['name'],
                    'type': TYPE_MAP.get(p['kind'], 'unknown'),
                    'kind': p['kind'],
                } for p in params],
                'return_type': None,
            }

    # Full analysis pass
    for s in ast.get('body', []):
        a._check_stmt(s)

    symbols = list(a.symbol_table.values())

    # SDD evaluation table
    sdd = []
    _sdd_walk(ast, sdd)

    # Type-checking details
    type_checks = []
    sym_map = a.symbol_table
    _type_check_walk(ast, sym_map, type_checks)

    # Scope analysis
    scopes = _scope_analysis(ast, sym_map)

    return {
        'symbols':       symbols,
        'errors':        a.errors,
        'sdd':           sdd,
        'grammar_rules': NOVA_SDD_SCHEMA,
        'type_checks':   type_checks,
        'scopes':        scopes,
    }
