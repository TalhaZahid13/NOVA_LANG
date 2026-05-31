from tokenizer import tokenize

input_string = "num age = 30; decimal salary = 5000.5;"

tokens = tokenize(input_string)
for token in tokens:
    print(token)