# s.explain(anything): a concept, a formula, an equation, a matrix, a function, a number, a list, a graph  (Basix 3.48.0)
s = A.Scene(text='', name='explain.py', size=(1280, 720), line_numbers=False)

def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)

s.explain('eigenvectors')                    # a concept by name   (s.concepts() lists them)
s.explain('x^3 - 3x')                        # a formula: graph, roots, slope, area, Newton
s.explain('x^2 - 5x + 6 = 0')                # an equation: the quadratic formula, then the graph
s.explain(((2, 1), (1, 2)))                  # a matrix: map, determinant, eigenvectors, inverse
s.explain(fib, 5)                            # a function: its call tree
s.explain(360)                               # a number: binary, prime factors
s.explain(48, 18)                            # two numbers: Euclid's gcd
s.explain([5, 2, 9, 1, 7, 3])                # a list: sorted, mean, median
s.explain({'A': 'BC', 'B': 'AD', 'C': 'AD', 'D': 'BC'})   # a graph: BFS and DFS
