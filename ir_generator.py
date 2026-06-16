# ir_generator.py — NovaLang Three-Address Code (TAC) Generator
#
# Each instruction is a dict:
#   { 'op': str, 'dest': str|None, 'src1': str|None, 'src2': str|None,
#     'op_sym': str|None, 'label': str|None, 'target': str|None,
#     'func': str|None, 'args': list|None, 'text': str }


class IRGenerator:
    def __init__(self):
        self.instructions = []
        self._temp  = 0
        self._label = 0
        self._loop_stack   = []   # (L_start, L_end) per loop level
        self._current_func = None

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _new_temp(self):
        self._temp += 1
        return f't{self._temp}'

    def _new_label(self):
        self._label += 1
        return f'L{self._label}'

    def _emit(self, instr):
        self.instructions.append(instr)

    # ── Public entry point ────────────────────────────────────────────────────

    def generate(self, ast):
        """Generate TAC for a NovaLang AST. Returns list of instruction dicts."""
        self.instructions = []
        self._temp  = 0
        self._label = 0
        if ast and ast.get('node') == 'Program':
            for stmt in ast.get('body', []):
                self._gen_stmt(stmt)
        return self.instructions

    # ── Statement dispatch ────────────────────────────────────────────────────

    def _gen_stmt(self, stmt):
        n = stmt.get('node')

        if n == 'VarDecl':
            self._gen_var_decl(stmt)

        elif n == 'Assignment':
            place = self._gen_expr(stmt['value'])
            self._emit({
                'op': 'assign', 'dest': stmt['name'], 'src1': place,
                'text': f'    {stmt["name"]} = {place}',
            })

        elif n == 'Increment':
            op  = '+' if stmt['op'] == '++' else '-'
            t   = self._new_temp()
            nm  = stmt['name']
            self._emit({'op': 'binop', 'dest': t, 'src1': nm, 'src2': '1',
                        'op_sym': op, 'text': f'    {t} = {nm} {op} 1'})
            self._emit({'op': 'assign', 'dest': nm, 'src1': t,
                        'text': f'    {nm} = {t}'})

        elif n == 'Show':
            place = self._gen_expr(stmt['expr'])
            self._emit({'op': 'print', 'src1': place,
                        'text': f'    print {place}'})

        elif n == 'Take':
            self._emit({'op': 'read', 'dest': stmt['name'],
                        'text': f'    read {stmt["name"]}'})

        elif n == 'If':
            self._gen_if(stmt)

        elif n == 'While':
            self._gen_while(stmt)

        elif n == 'For':
            self._gen_for(stmt)

        elif n == 'FuncDecl':
            self._gen_func(stmt)

        elif n == 'Return':
            if stmt.get('value'):
                place = self._gen_expr(stmt['value'])
                self._emit({'op': 'return', 'src1': place,
                            'text': f'    return {place}'})
            else:
                self._emit({'op': 'return', 'text': '    return'})

        elif n == 'Break':
            if self._loop_stack:
                _, L_end = self._loop_stack[-1]
                self._emit({'op': 'jump', 'target': L_end,
                            'text': f'    goto {L_end}    ; stop'})

        elif n == 'Continue':
            if self._loop_stack:
                L_start, _ = self._loop_stack[-1]
                self._emit({'op': 'jump', 'target': L_start,
                            'text': f'    goto {L_start}    ; skip'})

        elif n == 'ExprStmt':
            self._gen_expr(stmt['expr'])

    # ── Control-flow helpers ──────────────────────────────────────────────────

    def _gen_var_decl(self, stmt):
        name = stmt['name']
        if stmt.get('init') is not None:
            place = self._gen_expr(stmt['init'])
            self._emit({'op': 'assign', 'dest': name, 'src1': place,
                        'text': f'    {name} = {place}'})
        else:
            self._emit({'op': 'assign', 'dest': name, 'src1': '0',
                        'text': f'    {name} = 0'})

    def _gen_if(self, stmt):
        cond  = self._gen_expr(stmt['cond'])
        L_else = self._new_label()
        L_end  = self._new_label()

        self._emit({'op': 'if_false', 'src1': cond, 'target': L_else,
                    'text': f'    if_false {cond} goto {L_else}'})
        for s in stmt.get('then', []):
            self._gen_stmt(s)

        if stmt.get('else'):
            self._emit({'op': 'jump', 'target': L_end,
                        'text': f'    goto {L_end}'})
            self._emit({'op': 'label', 'label': L_else,
                        'text': f'{L_else}:'})
            for s in stmt['else']:
                self._gen_stmt(s)
            self._emit({'op': 'label', 'label': L_end,
                        'text': f'{L_end}:'})
        else:
            self._emit({'op': 'label', 'label': L_else,
                        'text': f'{L_else}:'})

    def _gen_while(self, stmt):
        L_start = self._new_label()
        L_end   = self._new_label()
        self._loop_stack.append((L_start, L_end))

        self._emit({'op': 'label', 'label': L_start, 'text': f'{L_start}:'})
        cond = self._gen_expr(stmt['cond'])
        self._emit({'op': 'if_false', 'src1': cond, 'target': L_end,
                    'text': f'    if_false {cond} goto {L_end}'})
        for s in stmt.get('body', []):
            self._gen_stmt(s)
        self._emit({'op': 'jump', 'target': L_start,
                    'text': f'    goto {L_start}'})
        self._emit({'op': 'label', 'label': L_end, 'text': f'{L_end}:'})

        self._loop_stack.pop()

    def _gen_for(self, stmt):
        L_start = self._new_label()
        L_end   = self._new_label()
        self._loop_stack.append((L_start, L_end))

        if stmt.get('init'):
            self._gen_stmt(stmt['init'])

        self._emit({'op': 'label', 'label': L_start, 'text': f'{L_start}:'})

        if stmt.get('cond'):
            cond = self._gen_expr(stmt['cond'])
            self._emit({'op': 'if_false', 'src1': cond, 'target': L_end,
                        'text': f'    if_false {cond} goto {L_end}'})

        for s in stmt.get('body', []):
            self._gen_stmt(s)

        if stmt.get('update'):
            self._gen_stmt(stmt['update'])

        self._emit({'op': 'jump', 'target': L_start,
                    'text': f'    goto {L_start}'})
        self._emit({'op': 'label', 'label': L_end, 'text': f'{L_end}:'})

        self._loop_stack.pop()

    def _gen_func(self, stmt):
        name   = stmt['name']
        params = [p['name'] for p in stmt.get('params', [])]
        prev   = self._current_func
        self._current_func = name

        self._emit({'op': 'func_begin', 'func': name, 'args': params,
                    'text': f'\nfunc {name}({", ".join(params)}):'})
        for s in stmt.get('body', []):
            self._gen_stmt(s)
        self._emit({'op': 'func_end', 'func': name, 'text': 'endfunc\n'})

        self._current_func = prev

    # ── Expression generation (returns the "place" holding the value) ─────────

    def _gen_expr(self, expr):
        if expr is None:
            return '?'
        n = expr.get('node')

        if n == 'Literal':
            v = expr['value']
            if isinstance(v, str):
                return f'"{v}"'
            if isinstance(v, bool):
                return 'true' if v else 'false'
            return str(v)

        if n == 'Identifier':
            return expr['name']

        if n == 'BinaryOp':
            lp = self._gen_expr(expr['left'])
            rp = self._gen_expr(expr['right'])
            t  = self._new_temp()
            op = expr['op']
            self._emit({'op': 'binop', 'dest': t, 'src1': lp, 'src2': rp,
                        'op_sym': op, 'text': f'    {t} = {lp} {op} {rp}'})
            return t

        if n == 'UnaryOp':
            op  = expr['op']
            src = self._gen_expr(expr['operand'])
            t   = self._new_temp()
            if op == '-':
                self._emit({'op': 'unary_neg', 'dest': t, 'src1': src,
                            'text': f'    {t} = -{src}'})
            else:  # '!'
                self._emit({'op': 'unary_not', 'dest': t, 'src1': src,
                            'text': f'    {t} = !{src}'})
            return t

        if n == 'PostfixOp':
            # Evaluate current value into a temp, then update the variable
            src  = self._gen_expr(expr['operand'])
            t    = self._new_temp()
            self._emit({'op': 'assign', 'dest': t, 'src1': src,
                        'text': f'    {t} = {src}'})
            op   = '+' if expr['op'] == '++' else '-'
            t2   = self._new_temp()
            self._emit({'op': 'binop', 'dest': t2, 'src1': src, 'src2': '1',
                        'op_sym': op, 'text': f'    {t2} = {src} {op} 1'})
            if expr['operand'].get('node') == 'Identifier':
                nm = expr['operand']['name']
                self._emit({'op': 'assign', 'dest': nm, 'src1': t2,
                            'text': f'    {nm} = {t2}'})
            return t   # return original value (post-fix semantics)

        if n == 'Call':
            arg_places = [self._gen_expr(a) for a in expr.get('args', [])]
            for ap in arg_places:
                self._emit({'op': 'param', 'src1': ap,
                            'text': f'    param {ap}'})
            t = self._new_temp()
            self._emit({'op': 'call', 'dest': t, 'func': expr['func'],
                        'args': arg_places,
                        'text': f'    {t} = call {expr["func"]}, {len(arg_places)}'})
            return t

        return '?'


# ── Public API ────────────────────────────────────────────────────────────────

def generate_ir(ast):
    """Generate Three-Address Code from a NovaLang AST.

    Returns list of instruction dicts, each having a 'text' field.
    """
    gen = IRGenerator()
    return gen.generate(ast)
