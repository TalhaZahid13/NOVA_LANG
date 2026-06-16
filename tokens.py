# tokens.py — NovaLang token definitions

KEYWORDS = [
    'nova', 'close',
    'num', 'decimal', 'dec', 'word', 'letter', 'flag',
    'yes', 'no',
    'check', 'otherwise',
    'repeat', 'cycle',
    'show', 'take',
    'send', 'task',
    'stop', 'skip',
]

KEYWORD_ALIASES = {
    'dec': 'decimal',
}

TYPE_KEYWORDS = {'num', 'decimal', 'word', 'letter', 'flag'}

OPERATORS = {
    '+':  'NOVA_ADD',     '-':  'NOVA_SUB',     '*':  'NOVA_MUL',
    '/':  'NOVA_DIV',     '%':  'NOVA_REM',      '=':  'NOVA_SET',
    '==': 'NOVA_SAME',   '!=': 'NOVA_DIFF',     '>':  'NOVA_HIGH',
    '<':  'NOVA_LOW',    '>=': 'NOVA_HIGH_EQ',  '<=': 'NOVA_LOW_EQ',
    '&&': 'NOVA_AND',    '||': 'NOVA_OR',        '!':  'NOVA_NOT',
    '++': 'NOVA_UP',     '--': 'NOVA_DOWN',
}

TOKENS = {
    'KEYWORD':        'KEYWORD',
    'IDENTIFIER':     'IDENTIFIER',
    'INT_CONST':      'INT_CONST',
    'FLOAT_CONST':    'FLOAT_CONST',
    'STRING_CONST':   'STRING_CONST',
    'CHAR_CONST':     'CHAR_CONST',
    'BOOL_CONST':     'BOOL_CONST',
    'OPERATOR':       'OPERATOR',
    'SEMICOLON':      'SEMICOLON',
    'COMMA':          'COMMA',
    'LEFT_PAREN':     'LEFT_PAREN',
    'RIGHT_PAREN':    'RIGHT_PAREN',
    'LEFT_BRACE':     'LEFT_BRACE',
    'RIGHT_BRACE':    'RIGHT_BRACE',
    'LEFT_BRACKET':   'LEFT_BRACKET',
    'RIGHT_BRACKET':  'RIGHT_BRACKET',
}
