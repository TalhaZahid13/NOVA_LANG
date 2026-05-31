TYPE_MAP = {
    'num': 'int',
    'decimal': 'float',
    'word': 'string',
    'letter': 'string',
    'flag': 'bool'
}


def analyze(ast):
    """Return {'symbols': {...}, 'errors': [...]}"""
    symbols = {}
    errors = []

    def expr_type(node):
        if not node:
            return None
        n = node.get('node')
        if n == 'Literal':
            return node.get('type')
        if n == 'Identifier':
            name = node.get('name')
            if name in symbols:
                return symbols[name]
            errors.append(f'Undeclared identifier {name}')
            return None
        if n == 'BinaryOp':
            op = node.get('op')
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

    def check_stmt(stmt):
        kind = stmt.get('node')
        if kind == 'VarDecl':
            vkind = stmt.get('kind')
            name = stmt.get('name')
            vtype = TYPE_MAP.get(vkind, None)
            if name in symbols:
                errors.append(f'Redeclaration of {name}')
            symbols[name] = vtype
            init = stmt.get('init')
            if init:
                it = expr_type(init)
                if it and vtype and it != vtype:
                    # allow int -> float
                    if not (it == 'int' and vtype == 'float'):
                        errors.append(f'Type mismatch for {name}: {vtype} expected, got {it}')
        elif kind == 'Assignment':
            name = stmt.get('name')
            if name not in symbols:
                errors.append(f'Assignment to undeclared variable {name}')
                return
            vtype = symbols[name]
            it = expr_type(stmt.get('value'))
            if it and vtype and it != vtype:
                if not (it == 'int' and vtype == 'float'):
                    errors.append(f'Type mismatch in assignment to {name}: {vtype} expected, got {it}')
        elif kind == 'If':
            ct = expr_type(stmt.get('cond'))
            if ct != 'bool':
                errors.append('Condition in check must be boolean')
            for s in stmt.get('then', []):
                check_stmt(s)
            for s in (stmt.get('else') or []):
                check_stmt(s)
        elif kind == 'Show':
            # allow any type; no-op
            pass

    # analyze program body
    if not ast or ast.get('node') != 'Program':
        errors.append('Invalid AST')
        return {'symbols': symbols, 'errors': errors}

    for s in ast.get('body', []):
        check_stmt(s)

    return {'symbols': symbols, 'errors': errors}
