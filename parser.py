from tokens import TOKENS


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.i = 0

    def peek(self):
        if self.i < len(self.tokens):
            return self.tokens[self.i]
        return None

    def advance(self):
        tok = self.peek()
        if tok:
            self.i += 1
        return tok

    def expect(self, ttype, value=None):
        tok = self.peek()
        if not tok or tok['type'] != ttype or (value is not None and tok.get('value') != value):
            raise ParseError(f"Expected {ttype} {value}, got {tok}")
        return self.advance()

    def parse(self):
        prog = {'node': 'Program', 'body': []}
        tok = self.peek()
        if tok and tok['type'] == TOKENS['KEYWORD'] and tok['value'] == 'nova':
            self.advance()
        else:
            raise ParseError('Program must start with "nova"')

        # optional block
        if self.peek() and self.peek()['type'] == TOKENS['LEFT_BRACE']:
            prog['body'] = self.parse_block()
        else:
            raise ParseError('Expected block after nova')

        # expect close
        tok = self.peek()
        if tok and tok['type'] == TOKENS['KEYWORD'] and tok['value'] == 'close':
            self.advance()

        return prog

    def parse_block(self):
        stmts = []
        self.expect(TOKENS['LEFT_BRACE'])
        while True:
            tok = self.peek()
            if not tok:
                raise ParseError('Unterminated block')
            if tok['type'] == TOKENS['RIGHT_BRACE']:
                self.advance()
                break
            stmts.append(self.parse_statement())
        return stmts

    def parse_statement(self):
        tok = self.peek()
        if tok['type'] == TOKENS['KEYWORD'] and tok['value'] in ('num', 'decimal', 'word', 'letter', 'flag'):
            return self.parse_var_decl()
        if tok['type'] == TOKENS['KEYWORD'] and tok['value'] == 'check':
            return self.parse_if()
        if tok['type'] == TOKENS['KEYWORD'] and tok['value'] == 'show':
            return self.parse_show()
        # assignment or expression statement
        if tok['type'] == TOKENS['IDENTIFIER']:
            # assignment
            return self.parse_assignment()
        # fallback: consume token and ignore
        self.advance()
        return {'node': 'Empty'}

    def parse_var_decl(self):
        kind = self.advance()['value']
        name_tok = self.expect(TOKENS['IDENTIFIER'])
        name = name_tok['value']
        # optional '=' initializer
        init = None
        if self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] and self.peek()['value'] == '=':
            self.advance()
            init = self.parse_expression()
        # semicolon
        if self.peek() and self.peek()['type'] == TOKENS['SEMICOLON']:
            self.advance()
        return {'node': 'VarDecl', 'kind': kind, 'name': name, 'init': init}

    def parse_assignment(self):
        name = self.advance()['value']
        # expect '='
        if self.peek() and self.peek()['type'] == TOKENS['OPERATOR'] and self.peek()['value'] == '=':
            self.advance()
            expr = self.parse_expression()
            if self.peek() and self.peek()['type'] == TOKENS['SEMICOLON']:
                self.advance()
            return {'node': 'Assignment', 'name': name, 'value': expr}
        else:
            raise ParseError('Expected assignment operator')

    def parse_if(self):
        # 'check' already peeked
        self.advance()
        self.expect(TOKENS['LEFT_PAREN'])
        cond = self.parse_expression()
        self.expect(TOKENS['RIGHT_PAREN'])
        then_block = None
        if self.peek() and self.peek()['type'] == TOKENS['LEFT_BRACE']:
            then_block = self.parse_block()
        else:
            raise ParseError('Expected block after check condition')
        otherwise = None
        if self.peek() and self.peek()['type'] == TOKENS['KEYWORD'] and self.peek()['value'] == 'otherwise':
            self.advance()
            if self.peek() and self.peek()['type'] == TOKENS['LEFT_BRACE']:
                otherwise = self.parse_block()
            else:
                raise ParseError('Expected block after otherwise')
        return {'node': 'If', 'cond': cond, 'then': then_block, 'else': otherwise}

    def parse_show(self):
        # show ( expr ) ;
        self.advance()
        self.expect(TOKENS['LEFT_PAREN'])
        expr = self.parse_expression()
        self.expect(TOKENS['RIGHT_PAREN'])
        if self.peek() and self.peek()['type'] == TOKENS['SEMICOLON']:
            self.advance()
        return {'node': 'Show', 'expr': expr}

    # Simple expression parser with precedence (binary ops)
    def parse_expression(self, min_prec=0):
        left = self.parse_primary()
        while True:
            op = self.peek()
            if not op or op['type'] != TOKENS['OPERATOR']:
                break
            prec = self.precedence(op['value'])
            if prec < min_prec:
                break
            op_sym = op['value']
            self.advance()
            right = self.parse_expression(prec + 1)
            left = {'node': 'BinaryOp', 'op': op_sym, 'left': left, 'right': right}
        return left

    def parse_primary(self):
        tok = self.peek()
        if not tok:
            raise ParseError('Unexpected end in expression')
        if tok['type'] == TOKENS['INT_CONST']:
            self.advance(); return {'node': 'Literal', 'type': 'int', 'value': tok['value']}
        if tok['type'] == TOKENS['FLOAT_CONST']:
            self.advance(); return {'node': 'Literal', 'type': 'float', 'value': tok['value']}
        if tok['type'] == TOKENS['STRING_CONST']:
            self.advance(); return {'node': 'Literal', 'type': 'string', 'value': tok['value']}
        if tok['type'] == TOKENS['BOOL_CONST']:
            self.advance(); return {'node': 'Literal', 'type': 'bool', 'value': tok['value']}
        if tok['type'] == TOKENS['IDENTIFIER']:
            self.advance(); return {'node': 'Identifier', 'name': tok['value']}
        if tok['type'] == TOKENS['LEFT_PAREN']:
            self.advance()
            expr = self.parse_expression()
            self.expect(TOKENS['RIGHT_PAREN'])
            return expr
        raise ParseError(f'Unexpected token in primary: {tok}')

    def precedence(self, op):
        prec_map = {
            '||': 1, '&&': 2,
            '==': 3, '!=': 3, '>': 3, '<': 3, '>=': 3, '<=': 3,
            '+': 4, '-': 4,
            '*': 5, '/': 5, '%': 5,
        }
        return prec_map.get(op, 0)


def parse(tokens, mode='L0'):
    mode = (mode or 'L0').upper()
    if mode == 'L1':
        return parse_ll1(tokens)
    if mode in ('SLR', 'LR1', 'LALR'):
        # Lazy import avoids circular dependency (lr_parsers imports ParseError).
        from lr_parsers import parse_with_mode
        return parse_with_mode(tokens, mode=mode)
    # Default to recursive-descent (L0)
    return parse_recursive(tokens)


def parse_recursive(tokens):
    p = Parser(tokens)
    try:
        ast = p.parse()
        return ast, []
    except ParseError as e:
        return None, [str(e)]


def parse_ll1(tokens):
    # A simple table-driven / iterative LL-style parser for the same grammar.
    # This is a constrained implementation: it recognizes the Program -> 'nova' '{' stmts '}' 'close'
    i = 0
    errors = []

    def peek():
        return tokens[i] if i < len(tokens) else None

    def advance():
        nonlocal i
        t = peek()
        i += 1
        return t

    def expect(ttype, value=None):
        t = peek()
        if not t or t['type'] != ttype or (value is not None and t.get('value') != value):
            raise ParseError(f"Expected {ttype} {value}, got {t}")
        return advance()

    try:
        prog = {'node': 'Program', 'body': []}
        t = peek()
        if not t or t['type'] != TOKENS['KEYWORD'] or t['value'] != 'nova':
            raise ParseError('Program must start with "nova"')
        advance()
        if not peek() or peek()['type'] != TOKENS['LEFT_BRACE']:
            raise ParseError('Expected block after nova')
        # parse block
        expect(TOKENS['LEFT_BRACE'])
        # expression helpers using same token index i
        def precedence(op):
            prec_map = {
                '||': 1, '&&': 2,
                '==': 3, '!=': 3, '>': 3, '<': 3, '>=': 3, '<=': 3,
                '+': 4, '-': 4,
                '*': 5, '/': 5, '%': 5,
            }
            return prec_map.get(op, 0)

        def parse_primary_ll():
            t = peek()
            if not t:
                raise ParseError('Unexpected end in expression')
            if t['type'] == TOKENS['INT_CONST']:
                advance(); return {'node': 'Literal', 'type': 'int', 'value': t['value']}
            if t['type'] == TOKENS['FLOAT_CONST']:
                advance(); return {'node': 'Literal', 'type': 'float', 'value': t['value']}
            if t['type'] == TOKENS['STRING_CONST']:
                advance(); return {'node': 'Literal', 'type': 'string', 'value': t['value']}
            if t['type'] == TOKENS['BOOL_CONST']:
                advance(); return {'node': 'Literal', 'type': 'bool', 'value': t['value']}
            if t['type'] == TOKENS['IDENTIFIER']:
                advance(); return {'node': 'Identifier', 'name': t['value']}
            if t['type'] == TOKENS['LEFT_PAREN']:
                advance(); expr = parse_expression_ll(0); expect(TOKENS['RIGHT_PAREN']); return expr
            raise ParseError(f'Unexpected token in primary: {t}')

        def parse_expression_ll(min_prec=0):
            left = parse_primary_ll()
            while True:
                op = peek()
                if not op or op['type'] != TOKENS['OPERATOR']:
                    break
                prec = precedence(op['value'])
                if prec < min_prec:
                    break
                op_sym = op['value']
                advance()
                right = parse_expression_ll(prec + 1)
                left = {'node': 'BinaryOp', 'op': op_sym, 'left': left, 'right': right}
            return left
        while True:
            t = peek()
            if not t:
                raise ParseError('Unterminated block')
            if t['type'] == TOKENS['RIGHT_BRACE']:
                advance(); break
            # statement parsing in LL style: decide by token
            if t['type'] == TOKENS['KEYWORD'] and t['value'] in ('num', 'decimal', 'word', 'letter', 'flag'):
                kind = advance()['value']
                name = expect(TOKENS['IDENTIFIER'])['value']
                init = None
                if peek() and peek()['type'] == TOKENS['OPERATOR'] and peek()['value'] == '=':
                    advance()
                    # expression: use full precedence-aware parser
                    init = parse_expression_ll()
                if peek() and peek()['type'] == TOKENS['SEMICOLON']:
                    advance()
                prog['body'].append({'node': 'VarDecl', 'kind': kind, 'name': name, 'init': init})
                continue
            if t['type'] == TOKENS['KEYWORD'] and t['value'] == 'show':
                advance(); expect(TOKENS['LEFT_PAREN'])
                expr = parse_expression_ll()
                expect(TOKENS['RIGHT_PAREN'])
                if peek() and peek()['type'] == TOKENS['SEMICOLON']:
                    advance()
                prog['body'].append({'node': 'Show', 'expr': expr})
                continue
            if t['type'] == TOKENS['IDENTIFIER']:
                name = advance()['value']
                if peek() and peek()['type'] == TOKENS['OPERATOR'] and peek()['value'] == '=':
                    advance()
                    val = parse_expression_ll()
                    if peek() and peek()['type'] == TOKENS['SEMICOLON']:
                        advance()
                    prog['body'].append({'node': 'Assignment', 'name': name, 'value': val})
                    continue
                else:
                    raise ParseError('Expected assignment operator')
            if t['type'] == TOKENS['KEYWORD'] and t['value'] == 'check':
                advance()
                expect(TOKENS['LEFT_PAREN'])
                cond = parse_expression_ll()
                expect(TOKENS['RIGHT_PAREN'])
                # then block
                expect(TOKENS['LEFT_BRACE'])
                then_stmts = []
                while peek() and peek()['type'] != TOKENS['RIGHT_BRACE']:
                    # only handles show in then
                    nt = peek()
                    if nt['type'] == TOKENS['KEYWORD'] and nt['value'] == 'show':
                        advance(); expect(TOKENS['LEFT_PAREN'])
                        s = advance()
                        val = {'node': 'Literal', 'type': 'string' if s['type']==TOKENS['STRING_CONST'] else 'int', 'value': s['value']}
                        expect(TOKENS['RIGHT_PAREN'])
                        if peek() and peek()['type'] == TOKENS['SEMICOLON']: advance()
                        then_stmts.append({'node': 'Show', 'expr': val})
                    else:
                        advance()
                expect(TOKENS['RIGHT_BRACE'])
                # otherwise
                otherwise = None
                if peek() and peek()['type'] == TOKENS['KEYWORD'] and peek()['value'] == 'otherwise':
                    advance(); expect(TOKENS['LEFT_BRACE'])
                    else_stmts = []
                    while peek() and peek()['type'] != TOKENS['RIGHT_BRACE']:
                        nt = peek()
                        if nt['type'] == TOKENS['KEYWORD'] and nt['value'] == 'show':
                            advance(); expect(TOKENS['LEFT_PAREN'])
                            s = advance(); val = {'node': 'Literal', 'type': 'string' if s['type']==TOKENS['STRING_CONST'] else 'int', 'value': s['value']}
                            expect(TOKENS['RIGHT_PAREN'])
                            if peek() and peek()['type'] == TOKENS['SEMICOLON']: advance()
                            else_stmts.append({'node': 'Show', 'expr': val})
                        else:
                            advance()
                    expect(TOKENS['RIGHT_BRACE'])
                    otherwise = else_stmts
                cond_node = cond
                prog['body'].append({'node': 'If', 'cond': cond_node, 'then': then_stmts, 'else': otherwise})
                continue
            # unknown: consume
            advance()
        # after block
        if peek() and peek()['type'] == TOKENS['KEYWORD'] and peek()['value'] == 'close':
            advance()
        return prog, []
    except ParseError as e:
        return None, [str(e)]


def parse(tokens, mode='L0'):
    if mode == 'L1':
        return parse_ll1(tokens)
    return parse_recursive(tokens)
