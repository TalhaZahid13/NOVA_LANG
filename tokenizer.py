# tokenizer.py — NovaLang Lexical Analyzer
# Produces full token stream with line/column tracking.
# Handles: comments, string/char literals, all operators, all separators.

from tokens import KEYWORDS, KEYWORD_ALIASES, TYPE_KEYWORDS, TOKENS


def tokenize(source):
    """Tokenize NovaLang source code.

    Returns (tokens, errors).
    Each token dict: {type, value, line, col}
    """
    tokens = []
    errors = []
    i, line, col = 0, 1, 1
    n = len(source)

    def emit(ttype, value, ln, cn):
        tokens.append({'type': ttype, 'value': value, 'line': ln, 'col': cn})

    while i < n:
        sl, sc = line, col   # save start position for current lexeme

        c = source[i]

        # ── Whitespace ────────────────────────────────────────────────────
        if c in ' \t\r':
            col += 1; i += 1
            continue

        if c == '\n':
            line += 1; col = 1; i += 1
            continue

        # ── Single-line comment  // … ─────────────────────────────────────
        if source[i:i+2] == '//':
            while i < n and source[i] != '\n':
                i += 1
            continue

        # ── Multi-line comment  /* … */ ───────────────────────────────────
        if source[i:i+2] == '/*':
            i += 2; col += 2
            while i < n:
                if source[i] == '\n':
                    line += 1; col = 1; i += 1
                elif source[i:i+2] == '*/':
                    i += 2; col += 2
                    break
                else:
                    col += 1; i += 1
            continue

        # ── String literal  "…" ───────────────────────────────────────────
        if c == '"':
            j = i + 1
            while j < n and source[j] != '"' and source[j] != '\n':
                j += 1
            if j >= n or source[j] == '\n':
                errors.append(f'Unterminated string literal at line {sl}:{sc}')
                i = j
                continue
            emit(TOKENS['STRING_CONST'], source[i+1:j], sl, sc)
            col += j - i + 1; i = j + 1
            continue

        # ── Char literal  '…' ─────────────────────────────────────────────
        if c == "'":
            j = i + 1
            while j < n and source[j] != "'" and source[j] != '\n':
                j += 1
            if j >= n or source[j] == '\n':
                errors.append(f'Unterminated char literal at line {sl}:{sc}')
                i = j
                continue
            val = source[i+1:j]
            ttype = TOKENS['CHAR_CONST'] if len(val) == 1 else TOKENS['STRING_CONST']
            emit(ttype, val, sl, sc)
            col += j - i + 1; i = j + 1
            continue

        # ── Two-character operators (must precede single-char check) ───────
        two = source[i:i+2]
        if two in ('++', '--', '==', '!=', '>=', '<=', '&&', '||'):
            emit(TOKENS['OPERATOR'], two, sl, sc)
            i += 2; col += 2
            continue

        # ── Single-character operators ─────────────────────────────────────
        if c in '+-*/%=<>!':
            emit(TOKENS['OPERATOR'], c, sl, sc)
            i += 1; col += 1
            continue

        # ── Separators ────────────────────────────────────────────────────
        _SEP = {
            ';': TOKENS['SEMICOLON'],    ',': TOKENS['COMMA'],
            '(': TOKENS['LEFT_PAREN'],   ')': TOKENS['RIGHT_PAREN'],
            '{': TOKENS['LEFT_BRACE'],   '}': TOKENS['RIGHT_BRACE'],
            '[': TOKENS['LEFT_BRACKET'], ']': TOKENS['RIGHT_BRACKET'],
        }
        if c in _SEP:
            emit(_SEP[c], c, sl, sc)
            i += 1; col += 1
            continue

        # ── Numeric literals ──────────────────────────────────────────────
        if c.isdigit():
            j = i
            while j < n and source[j].isdigit():
                j += 1
            # Float?
            if j < n and source[j] == '.' and j + 1 < n and source[j+1].isdigit():
                j += 1
                while j < n and source[j].isdigit():
                    j += 1
                emit(TOKENS['FLOAT_CONST'], float(source[i:j]), sl, sc)
            else:
                emit(TOKENS['INT_CONST'], int(source[i:j]), sl, sc)
            col += j - i; i = j
            continue

        # ── Identifiers and keywords ──────────────────────────────────────
        if c.isalpha() or c == '_':
            j = i
            while j < n and (source[j].isalnum() or source[j] == '_'):
                j += 1
            word = source[i:j]
            canon = KEYWORD_ALIASES.get(word, word)

            if canon in KEYWORDS:
                if canon == 'yes':
                    emit(TOKENS['BOOL_CONST'], True, sl, sc)
                elif canon == 'no':
                    emit(TOKENS['BOOL_CONST'], False, sl, sc)
                else:
                    emit(TOKENS['KEYWORD'], canon, sl, sc)
            else:
                if not word[0].isalpha():
                    errors.append(f'Invalid identifier "{word}" at line {sl}:{sc}')
                else:
                    emit(TOKENS['IDENTIFIER'], word, sl, sc)
            col += j - i; i = j
            continue

        # ── Unknown character ──────────────────────────────────────────────
        errors.append(f'Invalid character \'{c}\' at line {sl}:{sc}')
        i += 1; col += 1

    return tokens, errors
