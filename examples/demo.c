#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include <string.h>
typedef struct{
    union{
        int int_data;
        double float_data;
        char* str_data;
        bool bool_data;
        char char_data;
    };
}DataType;

int main(void) {
    DataType var = (DataType){.str_data="Hello, World!"};
    for (int i = 0; i < strlen(var.str_data); i++) {
        printf("%c\n", var.str_data[i]);
    }
    return 0;
}
