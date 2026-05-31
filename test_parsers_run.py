from tokenizer import tokenize
from parser import parse

code = 'nova { num a = 1; show(a); } close'

for mode in ('L0','L1'):
    ast, errors = parse(tokenize(code), mode=mode)
    print(mode, 'errors=', errors)
    print(mode, 'ast=', ast)
