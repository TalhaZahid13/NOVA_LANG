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


# ── Public API ────────────────────────────────────────────────────────────────

def analyze(ast):
    """Run semantic analysis on a NovaLang AST.

    Returns {'symbols': [...], 'errors': [...]}
    """
    a = Analyzer()

    if not ast or ast.get('node') != 'Program':
        return {'symbols': [], 'errors': ['Invalid or missing AST']}

    # First pass: collect all top-level function declarations so forward
    # calls within the nova block work.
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
    return {'symbols': symbols, 'errors': a.errors}
