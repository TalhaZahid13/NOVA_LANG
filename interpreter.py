def run(ast):
    outputs = []
    env = {}

    def eval_expr(node):
        if node is None:
            return None
        n = node.get('node')
        if n == 'Literal':
            return node.get('value')
        if n == 'Identifier':
            return env.get(node.get('name'))
        if n == 'BinaryOp':
            l = eval_expr(node.get('left'))
            r = eval_expr(node.get('right'))
            op = node.get('op')
            try:
                if op == '+': return l + r
                if op == '-': return l - r
                if op == '*': return l * r
                if op == '/': return l / r
                if op == '%': return l % r
                if op == '==': return l == r
                if op == '!=': return l != r
                if op == '>': return l > r
                if op == '<': return l < r
                if op == '>=': return l >= r
                if op == '<=': return l <= r
                if op == '&&': return bool(l) and bool(r)
                if op == '||': return bool(l) or bool(r)
            except Exception:
                return None
        return None

    def exec_stmt(stmt):
        kind = stmt.get('node')
        if kind == 'VarDecl':
            name = stmt.get('name')
            init = stmt.get('init')
            env[name] = eval_expr(init) if init is not None else None
        elif kind == 'Assignment':
            env[stmt.get('name')] = eval_expr(stmt.get('value'))
        elif kind == 'Show':
            val = eval_expr(stmt.get('expr'))
            outputs.append(str(val))
        elif kind == 'If':
            cond = eval_expr(stmt.get('cond'))
            if cond:
                for s in stmt.get('then', []):
                    exec_stmt(s)
            else:
                for s in (stmt.get('else') or []):
                    exec_stmt(s)

    if not ast or ast.get('node') != 'Program':
        return outputs

    for s in ast.get('body', []):
        exec_stmt(s)

    return outputs
