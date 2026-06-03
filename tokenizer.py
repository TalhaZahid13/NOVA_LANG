# tokenizer.py
import re
from tokens import KEYWORDS, KEYWORD_ALIASES, OPERATORS, TOKENS


def is_keyword(word):
    return word in KEYWORDS


def tokenize(input_string):
    tokens = []

    # Regex groups: identifier | float | int | string (single or double) | operator | symbol
    regex = r"([a-zA-Z_][a-zA-Z0-9_]*)|(\d+\.\d+)|(\d+)|(\".*?\"|'.*?')|([+\-*/%=&|!<>]{1,2})|([(){};,])"

    for match in re.finditer(regex, input_string):
        identifier, float_num, int_num, string_literal, operator, symbol = match.groups()

        if identifier:
            low = identifier
            if is_keyword(low):
                low = KEYWORD_ALIASES.get(low, low)  # normalize alias -> canonical
                if low == 'yes':
                    tokens.append({'type': TOKENS['BOOL_CONST'], 'value': True})
                elif low == 'no':
                    tokens.append({'type': TOKENS['BOOL_CONST'], 'value': False})
                else:
                    tokens.append({'type': TOKENS['KEYWORD'], 'value': low})
            else:
                tokens.append({'type': TOKENS['IDENTIFIER'], 'value': identifier})
        elif float_num:
            tokens.append({'type': TOKENS['FLOAT_CONST'], 'value': float(float_num)})
        elif int_num:
            tokens.append({'type': TOKENS['INT_CONST'], 'value': int(int_num)})
        elif string_literal:
            # strip surrounding quotes
            sval = string_literal[1:-1]
            tokens.append({'type': TOKENS['STRING_CONST'], 'value': sval})
        elif operator:
            # keep operator symbol as value (e.g. '==', '>=')
            tokens.append({'type': TOKENS['OPERATOR'], 'value': operator})
        elif symbol:
            if symbol == ';':
                tokens.append({'type': TOKENS['SEMICOLON'], 'value': symbol})
            elif symbol == ',':
                tokens.append({'type': TOKENS['COMMA'], 'value': symbol})
            elif symbol == '{':
                tokens.append({'type': TOKENS['LEFT_BRACE'], 'value': symbol})
            elif symbol == '}':
                tokens.append({'type': TOKENS['RIGHT_BRACE'], 'value': symbol})
            elif symbol == '(':
                tokens.append({'type': TOKENS['LEFT_PAREN'], 'value': symbol})
            elif symbol == ')':
                tokens.append({'type': TOKENS['RIGHT_PAREN'], 'value': symbol})

    return tokens