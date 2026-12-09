s = A.Scene(text=' ', name='sort', size=(1280, 720))
s.sort_viz('quick', n=16)
s.sort_viz('merge', values=[9, 4, 7, 1, 8, 2, 6, 3, 5], max_seconds=12)

def my_sort(a):                      # any in-place sort works
    for i in range(1, len(a)):
        for j in range(i, 0, -1):
            if a[j - 1] > a[j]:
                a[j - 1], a[j] = a[j], a[j - 1]
s.sort_viz(my_sort, n=10, title='my own sort')
s.sort_race(['bubble', 'insertion', 'quick', my_sort], n=24)
