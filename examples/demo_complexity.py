# time real code on growing inputs and draw the curves
def bubble(a):
    a = list(a)
    for i in range(len(a)):
        for j in range(len(a) - 1 - i):
            if a[j] > a[j + 1]:
                a[j], a[j + 1] = a[j + 1], a[j]
    return a

def linear(a):
    return max(a)

s = A.Scene(text="# complexity\n", visible=False)
g, data = s.complexity({'bubble sort': bubble, 'sorted()': sorted, 'max()': linear}, sizes=[10, 20, 40, 80, 120])
