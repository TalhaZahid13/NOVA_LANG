# parser.py — NovaLang Recursive Descent Parser
#
# Grammar (abbreviated):
#   Program     -> 'nova' Block 'close'?
#   Block       -> '{' Statement* '}'
#   Statement   -> VarDecl | Assignment | IfStmt | WhileStmt | ForStmt
#                | ShowStmt | TakeStmt | ReturnStmt | BreakStmt | ContinueStmt
#                | FuncDecl | ExprStmt
#   Expression  -> LogicalOr
#   LogicalOr   -> LogicalAnd ('||' LogicalAnd)*
#   ...          (full precedence ladder)
#   Primary     -> Literal | Identifier ('(' Args ')')? | '(' Expression ')'

from tokens import TOKENS, TYPE_KEYWORDS


class ParseError(Exception):
    def __init__(self, msg, line=None, col=None):
        super().__init__(msg)
        self.msg  = msg
        self.line = line
        self.col  = col

    def __str__(self):
        loc = f' at line {self.line}:{self.col}' if self.line else ''
        return f'{self.msg}{loc}'


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.i      = 0
        self.errors = []

    # ── Token navigation ─────────────────────────────────────────────────────

    def peek(self, offset=0):
        idx = self.i + offset
        return self.tokens[idx] if idx < len(self.tokens) else None

    def advance(self):
        tok = self.peek()
        if tok:
            self.i += 1
        return tok

    def _loc(self):
        t = self.peek()
        return (t.get('line'), t.get('col')) if t else (None, None)

    def expect(self, ttype, value=None):
        tok = self.peek()
        ln, cn = self._loc()
        if not tok:
            raise ParseError(
                f'Expected {ttype}{(" " + repr(value)) if value is not None else ""}'
                f' but reached end of input', ln, cn)
        if tok['type'] != ttype:
            raise ParseError(
                f'Expected {ttype}{(" " + repr(value)) if value is not None else ""},'
                f' got {tok["type"]} ({repr(tok["value"])})',
                tok.get('line'), tok.get('col'))
        if value is not None and tok.get('value') != value:
            raise ParseError(
                f'Expected {repr(value)}, got {repr(tok["value"])}',
                tok.get('line'), tok.get('col'))
        return self.advance()

    def match(self, ttype, value=None):
        tok = self.peek()
        if not tok or tok['type'] != ttype:
            return False
        return value is None or tok.get('value') == value

    def consume_if(self, ttype, value=None):
        if self.match(ttype, value):
            return self.advance()
        return None

    # ── Error recovery ────────────────────────────────────────────────────────

    def _recover(self):
        """Skip to next ';' or '}' after a parse error."""
        while self.peek():
            tok = self.peek()
            if tok['type'] == TOKENS['SEMICOLON']:
                self.advance(); break
            if tok['type'] == TOKENS['RIGHT_BRACE']:
                break
            self.advance()

    # ── Program ───────────────────────────────────────────────────────────────

    def parse(self):
        # Collect top-level task declarations that appear BEFORE nova
        preamble = []
        while self.peek() and not (self.match(TOKENS['KEYWORD'], 'nova')):
            if self.match(TOKENS['KEYWORD'], 'task'):
                try:
                    preamble.append(self._parse_func())
                except ParseError as e:
                    self.errors.append(str(e))
                    self._recover()
            else:
                break   # unexpected token before nova

        ln, cn = self._loc()
        if not self.match(TOKENS['KEYWORD'], 'nova'):
            raise ParseError('Program must start with keyword "nova"', ln, cn)
        self.advance()

        body = self._parse_block()
        self.consume_if(TOKENS['KEYWORD'], 'close')

        # Collect top-level task declarations that appear AFTER close
        epilogue = []
        while self.peek():
            if self.match(TOKENS['KEYWORD'], 'task'):
                try:
                    epilogue.append(self._parse_func())
                except ParseError as e:
                    self.errors.append(str(e))
                    self._recover()
            else:
                self.advance()   # skip unknown tokens at end

        return {'node': 'Program', 'body': preamble + body + epilogue,
                'line': 1, 'col': 1}

    # ── Block  { stmts } ──────────────────────────────────────────────────────

    def _parse_block(self):
        self.expect(TOKENS['LEFT_BRACE'])
        stmts = []
        while self.peek():
            tok = self.peek()
            if tok['type'] == TOKENS['RIGHT_BRACE']:
                break
            if tok['type'] == TOKENS['KEYWORD'] and tok['value'] == 'close':
                break
            try:
                s = self._parse_stmt()
                if s:
                    stmts.append(s)
            except ParseError as e:
                self.errors.append(str(e))
                self._recover()
        self.expect(TOKENS['RIGHT_BRACE'])
        return stmts

    # ── Statements ───────────────────────────────────────────────────────────

    def _parse_stmt(self):
        tok = self.peek()
        if not tok:
            return None

        # Type keyword → variable declaration
        if tok['type'] == TOKENS['KEYWORD'] and tok['value'] in TYPE_KEYWORDS:
            return self._parse_var_decl()

        if tok['type'] == TOKENS['KEYWORD']:
            kw = tok['value']
            if kw == 'check':     return self._parse_if()
            if kw == 'repeat':    return self._parse_while()
            if kw == 'cycle':     return self._parse_for()
            if kw == 'show':      return self._parse_show()
            if kw == 'take':      return self._parse_take()
            if kw == 'send':      return self._parse_return()
            if kw == 'stop':      return self._parse_break()
            if kw == 'skip':      return self._parse_continue()
            if kw == 'task':      return self._parse_func()

        if tok['type'] == TOKENS['IDENTIFIER']:
            return self._parse_expr_stmt()

        ln, cn = tok.get('line'), tok.get('col')
        self.advance()
        raise ParseError(f'Unexpected token "{tok["value"]}"', ln, cn)

    def _parse_var_decl(self, require_semi=True):
        ln, cn = self._loc()
        kind = self.advance()['value']
        name_tok = self.expect(TOKENS['IDENTIFIER'])
        init = None
        if self.consume_if(TOKENS['OPERATOR'], '='):
            init = self._parse_expr()
        if require_semi:
            self.expect(TOKENS['SEMICOLON'])
        return {
            'node': 'VarDecl', 'kind': kind,
            'name': name_tok['value'], 'init': init,
            'line': ln, 'col': cn,
        }

    def _parse_expr_stmt(self):
        """identifier  ( '=' expr | '++' | '--' | '(' args ')' ) ';'"""
        name_tok = self.peek()
        ln, cn   = name_tok.get('line'), name_tok.get('col')
        next_tok = self.peek(1)

        if next_tok:
            # assignment
            if next_tok['type'] == TOKENS['OPERATOR'] and next_tok['value'] == '=':
                self.advance()               # consume name
                self.advance()               # consume '='
                expr = self._parse_expr()
                self.expect(TOKENS['SEMICOLON'])
                return {'node': 'Assignment', 'name': name_tok['value'],
                        'value': expr, 'line': ln, 'col': cn}

            # postfix  ++ / --
            if next_tok['type'] == TOKENS['OPERATOR'] and next_tok['value'] in ('++', '--'):
                self.advance()               # consume name
                op = self.advance()['value'] # consume op
                self.expect(TOKENS['SEMICOLON'])
                return {'node': 'Increment', 'name': name_tok['value'],
                        'op': op, 'line': ln, 'col': cn}

        # expression statement (function call etc.)
        expr = self._parse_expr()
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'ExprStmt', 'expr': expr, 'line': ln, 'col': cn}

    def _parse_if(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'check')
        self.expect(TOKENS['LEFT_PAREN'])
        cond = self._parse_expr()
        self.expect(TOKENS['RIGHT_PAREN'])
        then_b = self._parse_block()
        else_b = None
        if self.consume_if(TOKENS['KEYWORD'], 'otherwise'):
            else_b = self._parse_block()
        return {'node': 'If', 'cond': cond,
                'then': then_b, 'else': else_b,
                'line': ln, 'col': cn}

    def _parse_while(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'repeat')
        self.expect(TOKENS['LEFT_PAREN'])
        cond = self._parse_expr()
        self.expect(TOKENS['RIGHT_PAREN'])
        body = self._parse_block()
        return {'node': 'While', 'cond': cond, 'body': body,
                'line': ln, 'col': cn}

    def _parse_for(self):
        """cycle ( init ; cond ; update ) { body }"""
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'cycle')
        self.expect(TOKENS['LEFT_PAREN'])

        # Init: type id = expr   OR   id = expr   OR empty
        init = None
        if self.peek() and self.peek()['type'] == TOKENS['KEYWORD'] \
                       and self.peek()['value'] in TYPE_KEYWORDS:
            init = self._parse_var_decl(require_semi=False)
        elif self.peek() and self.peek()['type'] == TOKENS['IDENTIFIER']:
            itok = self.advance()
            self.expect(TOKENS['OPERATOR'], '=')
            iv = self._parse_expr()
            init = {'node': 'Assignment', 'name': itok['value'], 'value': iv,
                    'line': itok.get('line'), 'col': itok.get('col')}

        self.expect(TOKENS['SEMICOLON'])

        # Condition
        cond = None
        if not self.match(TOKENS['SEMICOLON']):
            cond = self._parse_expr()
        self.expect(TOKENS['SEMICOLON'])

        # Update: id++ | id-- | id = expr
        update = None
        if not self.match(TOKENS['RIGHT_PAREN']):
            utok = self.expect(TOKENS['IDENTIFIER'])
            nxt  = self.peek()
            if nxt and nxt['type'] == TOKENS['OPERATOR'] and nxt['value'] in ('++', '--'):
                uop = self.advance()['value']
                update = {'node': 'Increment', 'name': utok['value'], 'op': uop,
                          'line': utok.get('line'), 'col': utok.get('col')}
            elif nxt and nxt['type'] == TOKENS['OPERATOR'] and nxt['value'] == '=':
                self.advance()
                uv = self._parse_expr()
                update = {'node': 'Assignment', 'name': utok['value'], 'value': uv,
                          'line': utok.get('line'), 'col': utok.get('col')}
            else:
                raise ParseError(
                    f'Expected ++, --, or = in for-loop update',
                    utok.get('line'), utok.get('col'))

        self.expect(TOKENS['RIGHT_PAREN'])
        body = self._parse_block()
        return {'node': 'For', 'init': init, 'cond': cond,
                'update': update, 'body': body, 'line': ln, 'col': cn}

    def _parse_show(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'show')
        self.expect(TOKENS['LEFT_PAREN'])
        expr = self._parse_expr()
        self.expect(TOKENS['RIGHT_PAREN'])
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'Show', 'expr': expr, 'line': ln, 'col': cn}

    def _parse_take(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'take')
        ntok = self.expect(TOKENS['IDENTIFIER'])
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'Take', 'name': ntok['value'], 'line': ln, 'col': cn}

    def _parse_return(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'send')
        val = None
        if not self.match(TOKENS['SEMICOLON']):
            val = self._parse_expr()
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'Return', 'value': val, 'line': ln, 'col': cn}

    def _parse_break(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'stop')
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'Break', 'line': ln, 'col': cn}

    def _parse_continue(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'skip')
        self.expect(TOKENS['SEMICOLON'])
        return {'node': 'Continue', 'line': ln, 'col': cn}

    def _parse_func(self):
        ln, cn = self._loc()
        self.expect(TOKENS['KEYWORD'], 'task')
        ntok   = self.expect(TOKENS['IDENTIFIER'])
        self.expect(TOKENS['LEFT_PAREN'])
        params = []
        while not self.match(TOKENS['RIGHT_PAREN']):
            if not self.peek():
                raise ParseError('Unterminated function parameters', ln, cn)
            ptok = self.expect(TOKENS['KEYWORD'])
            if ptok['value'] not in TYPE_KEYWORDS:
                raise ParseError(
                    f'Expected type keyword in parameter list, got "{ptok["value"]}"',
                    ptok.get('line'), ptok.get('col'))
            pname = self.expect(TOKENS['IDENTIFIER'])
            params.append({'kind': ptok['value'], 'name': pname['value'],
                           'line': ptok.get('line'), 'col': ptok.get('col')})
            if not self.consume_if(TOKENS['COMMA']):
                break
        self.expect(TOKENS['RIGHT_PAREN'])
        body = self._parse_block()
        return {'node': 'FuncDecl', 'name': ntok['value'],
                'params': params, 'body': body,
                'line': ln, 'col': cn}

    # ── Expression hierarchy ─────────────────────────────────────────────────

    def _parse_expr(self):
        return self._logical_or()

    def _logical_or(self):
        left = self._logical_and()
        while self.match(TOKENS['OPERATOR'], '||'):
            op = self.advance()['value']
            right = self._logical_and()
            left = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _logical_and(self):
        left = self._equality()
        while self.match(TOKENS['OPERATOR'], '&&'):
            op = self.advance()['value']
            right = self._equality()
            left = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _equality(self):
        left = self._relational()
        while self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] \
              and self.peek()['value'] in ('==', '!='):
            op    = self.advance()['value']
            right = self._relational()
            left  = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _relational(self):
        left = self._additive()
        while self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] \
              and self.peek()['value'] in ('>', '<', '>=', '<='):
            op    = self.advance()['value']
            right = self._additive()
            left  = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _additive(self):
        left = self._multiplicative()
        while self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] \
              and self.peek()['value'] in ('+', '-'):
            op    = self.advance()['value']
            right = self._multiplicative()
            left  = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _multiplicative(self):
        left = self._unary()
        while self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] \
              and self.peek()['value'] in ('*', '/', '%'):
            op    = self.advance()['value']
            right = self._unary()
            left  = {'node': 'BinaryOp', 'op': op, 'left': left, 'right': right}
        return left

    def _unary(self):
        if self.match(TOKENS['OPERATOR'], '!'):
            self.advance()
            return {'node': 'UnaryOp', 'op': '!', 'operand': self._unary()}
        if self.match(TOKENS['OPERATOR'], '-'):
            self.advance()
            return {'node': 'UnaryOp', 'op': '-', 'operand': self._unary()}
        return self._postfix()

    def _postfix(self):
        expr = self._primary()
        if self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] \
                       and self.peek()['value'] in ('++', '--'):
            op = self.advance()['value']
            return {'node': 'PostfixOp', 'op': op, 'operand': expr}
        return expr

    def _primary(self):
        tok = self.peek()
        if not tok:
            raise ParseError('Unexpected end of input in expression')

        ln, cn = tok.get('line'), tok.get('col')

        if tok['type'] == TOKENS['INT_CONST']:
            self.advance()
            return {'node': 'Literal', 'type': 'int', 'value': tok['value'],
                    'line': ln, 'col': cn}

        if tok['type'] == TOKENS['FLOAT_CONST']:
            self.advance()
            return {'node': 'Literal', 'type': 'float', 'value': tok['value'],
                    'line': ln, 'col': cn}

        if tok['type'] == TOKENS['STRING_CONST']:
            self.advance()
            return {'node': 'Literal', 'type': 'string', 'value': tok['value'],
                    'line': ln, 'col': cn}

        if tok['type'] == TOKENS['CHAR_CONST']:
            self.advance()
            return {'node': 'Literal', 'type': 'char', 'value': tok['value'],
                    'line': ln, 'col': cn}

        if tok['type'] == TOKENS['BOOL_CONST']:
            self.advance()
            return {'node': 'Literal', 'type': 'bool', 'value': tok['value'],
                    'line': ln, 'col': cn}

        if tok['type'] == TOKENS['IDENTIFIER']:
            self.advance()
            name = tok['value']
            # Function call?
            if self.match(TOKENS['LEFT_PAREN']):
                self.advance()
                args = []
                while not self.match(TOKENS['RIGHT_PAREN']):
                    if not self.peek():
                        raise ParseError('Unterminated function call', ln, cn)
                    args.append(self._parse_expr())
                    if not self.consume_if(TOKENS['COMMA']):
                        break
                self.expect(TOKENS['RIGHT_PAREN'])
                return {'node': 'Call', 'func': name, 'args': args,
                        'line': ln, 'col': cn}
            return {'node': 'Identifier', 'name': name, 'line': ln, 'col': cn}

        if tok['type'] == TOKENS['LEFT_PAREN']:
            self.advance()
            expr = self._parse_expr()
            self.expect(TOKENS['RIGHT_PAREN'])
            return expr

        raise ParseError(
            f'Unexpected token in expression: {tok["type"]} ({repr(tok["value"])})',
            ln, cn)


# ── Public API ────────────────────────────────────────────────────────────────

def parse(tokens, mode='L0'):
    """Parse a NovaLang token stream. Returns (ast, errors)."""
    p = Parser(tokens)
    try:
        ast = p.parse()
        return ast, p.errors
    except ParseError as e:
        p.errors.append(str(e))
        return None, p.errors
