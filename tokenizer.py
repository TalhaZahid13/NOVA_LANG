# tokenizer.py
import re
from tokens import KEYWORDS, OPERATORS, TOKENS

# Function to check if a word is a keyword
def is_keyword(word):
    return word in KEYWORDS

# Function to check if a string is an operator
def is_operator(symbol):
    return symbol in OPERATORS

# Function to tokenize an input string
def tokenize(input_string):
    tokens = []
    
    # Updated regex pattern to match NovaLang code properly
    regex = r"([a-zA-Z_][a-zA-Z0-9_]*)|([0-9]+(?:\.[0-9]+)?)|(['\"].*?['\"])|([+\-*/%=&|!<>]{1,2})|([();,{}()])"

    matches = re.finditer(regex, input_string)

    for match in matches:
        identifier, number, string_literal, operator, symbol = match.groups()

        if identifier:
            if is_keyword(identifier):
                tokens.append({'type': TOKENS['KEYWORD'], 'value': identifier})
            else:
                tokens.append({'type': TOKENS['IDENTIFIER'], 'value': identifier})
        elif number:
            tokens.append({'type': TOKENS['INT_CONST'], 'value': number})
        elif string_literal:
            tokens.append({'type': TOKENS['STRING_CONST'], 'value': string_literal})
        elif operator:
            tokens.append({'type': TOKENS['OPERATOR'], 'value': OPERATORS.get(operator, operator)})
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