TYPE_MAP = {
    'num':     'int',
    'decimal': 'float',
    'dec':     'float',
    'word':    'string',
    'letter':  'string',
    'flag':    'bool',
}


def _literal_value(node):
    """Return a display-friendly string for an expression node."""
    if not node:
        return None
    n = node.get('node')
    if n == 'Literal':
        v = node.get('value')
        if node.get('type') == 'string':
            return f'"{v}"'
        return str(v)
    if n == 'Identifier':
        return node.get('name')
    if n == 'BinaryOp':
        l = _literal_value(node.get('left'))
        r = _literal_value(node.get('right'))
        return f'{l} {node.get("op")} {r}'
    return '...'


def analyze(ast):
    """Return {'symbols': [...], 'errors': [...]}

    Each symbol entry: {name, kind, type, value, scope}
    """
    # Internal lookup: name -> type string (for type-checking)
    _types = {}
    symbol_table = {}   # name -> rich entry (ordered by insertion)
    errors = []

    def expr_type(node):
        if not node:
            return None
        n = node.get('node')
        if n == 'Literal':
            return node.get('type')
        if n == 'Identifier':
            name = node.get('name')
            if name in _types:
                return _types[name]
            errors.append(f'Undeclared identifier: {name}')
            return None
        if n == 'BinaryOp':
            op    = node.get('op')
            ltype = expr_type(node.get('left'))
            rtype = expr_type(node.get('right'))
            if op in ('+', '-', '*', '/', '%'):
                if ltype in ('int', 'float') and rtype in ('int', 'float'):
                    return 'float' if 'float' in (ltype, rtype) else 'int'
                errors.append(f'Arithmetic on non-numeric types: {ltype}, {rtype}')
                return None
            if op in ('==', '!=', '>', '<', '>=', '<='):
                return 'bool'
            if op in ('&&', '||'):
                if ltype == 'bool' and rtype == 'bool':
                    return 'bool'
                errors.append('Logical operators require boolean operands')
                return None
        return None

    def check_stmt(stmt, scope='global'):
        kind = stmt.get('node')

        if kind == 'VarDecl':
            vkind = stmt.get('kind')
            name  = stmt.get('name')
            vtype = TYPE_MAP.get(vkind, 'unknown')
            init  = stmt.get('init')

            if name in symbol_table:
                errors.append(f'Redeclaration of variable: {name}')
            else:
                symbol_table[name] = {
                    'name':  name,
                    'kind':  vkind or '?',
                    'type':  vtype,
                    'value': _literal_value(init) if init else '—',
                    'scope': scope,
                }
                _types[name] = vtype

            if init:
                it = expr_type(init)
                if it and vtype and it != vtype:
                    if not (it == 'int' and vtype == 'float'):
                        errors.append(
                            f'Type mismatch for "{name}": expected {vtype}, got {it}')

        elif kind == 'Assignment':
            name = stmt.get('name')
            if name not in _types:
                errors.append(f'Assignment to undeclared variable: {name}')
                return
            vtype = _types[name]
            it = expr_type(stmt.get('value'))
            if it and vtype and it != vtype:
                if not (it == 'int' and vtype == 'float'):
                    errors.append(
                        f'Type mismatch in assignment to "{name}": expected {vtype}, got {it}')
            # update stored value
            if name in symbol_table:
                symbol_table[name]['value'] = _literal_value(stmt.get('value'))

        elif kind == 'If':
            ct = expr_type(stmt.get('cond'))
            if ct != 'bool':
                errors.append('Condition in check must be boolean')
            for s in (stmt.get('then') or []):
                check_stmt(s, scope)
            for s in (stmt.get('else') or []):
                check_stmt(s, scope)

        elif kind == 'Show':
            pass  # any type allowed

    if not ast or ast.get('node') != 'Program':
        errors.append('Invalid or missing AST')
        return {'symbols': [], 'errors': errors}

    for s in ast.get('body', []):
        check_stmt(s)

    return {'symbols': list(symbol_table.values()), 'errors': errors}
