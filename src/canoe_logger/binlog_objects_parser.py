"""
    This module can be used to parse binlog_object.h file and write it to a p

    Copyright (c) 2023 by Vector Informatik GmbH.     All rights reserved.

    This software is copyright protected and proprietary to Vector Informatik GmbH.
    Vector Informatik GmbH grants to you only those rights as set out in the license conditions.
    All other rights remain with Vector Informatik GmbH.
"""

import re
import pathlib
import copy

# Mapping between binlog_objects.h and python ctypes "Data Types"
CTYPES_DATATYPES = {
        "BL_LPBYTE": "ctypes.POINTER(ctypes.c_uint8)",
        "BL_LPSTR": "ctypes.c_char_p",
        "BL_LPWSTR": "ctypes.c_wchar_p",
        "uint8_t": "ctypes.c_uint8",
        "uint16_t": "ctypes.c_uint16",
        "uint32_t": "ctypes.c_uint32",
        "uint64_t": "ctypes.c_uint64",
        "int8_t": "ctypes.c_int8",
        "int16_t": "ctypes.c_int16",
        "int32_t": "ctypes.c_int32",
        "int64_t": "ctypes.c_int64",
        "char" : "ctypes.c_char_p",
        "double": "ctypes.c_double",
        "SYSTEMTIME": "ctypes.c_uint64",
        "BL_PLONGLONG": "ctypes.POINTER(ctypes.c_ulonglong)",
                }

class Define:
    """ Class to represent a define in the Binlog Objects file """
    def __init__(self, name:str=None, value:str=None, comment:str=None):
        self.name = name
        self.value = value
        self.comment = comment
        self.indent = 4 * ' '

    def __str__(self):
        string_output = f'{self.name}{self.indent}={self.indent}{self.value}'
        if self.comment:
            string_output += f'{self.indent}#{self.comment}\n'
        else:
            string_output += "\n"
        return string_output

class BlockComment:
    """ Class to represent a Block Comment section in a Binlog Objects file"""
    def __init__(self, comment:str=None):
        self.comment = comment

    def __str__(self):
        return f"# {self.comment}\n"

class Struct:
    """ Class to represent a Typedef Struct in a Binlog Objects file """
    def __init__(self):
        self.name = None
        self.entries = []
        self.indent = 4* ' '

    def add_entry(self, struct_type:str, name:str, arr_size:int=None, comment:str=None):
        """ Adds an entry in a C like Structure object
        Keyword Arguments:
            struct_type:    Type of the Data type inside the struct as String
            name:           Name of the Struct member
            arr_size:       Array Size of the Member
            comment:        Comment for this member
        """
        self.entries.append({"Type": struct_type, "Name":name, "Size":arr_size,  "Comment":comment})

    def __str__(self):
        struct_definition = f"class {self.name}(ctypes.Structure):\n"
        struct_definition += self.indent + "_fields_=[\n"

        for datatype_entry in self.entries:
            ctypes_type = CTYPES_DATATYPES.get(datatype_entry["Type"], datatype_entry["Type"])
            var_name = datatype_entry["Name"]
            array_size = datatype_entry["Size"]

            if array_size is not None:
                struct_definition += f'{2*self.indent}("{var_name}",{2*self.indent}{ctypes_type}*{array_size}),'
            else:
                struct_definition += f'{2*self.indent}("{var_name}",{2*self.indent}{ctypes_type}),'

            # add comment on string
            if datatype_entry["Comment"]:
                struct_definition += f'{2*self.indent}# {datatype_entry["Comment"]}\n'
            else:
                struct_definition += "\n"

        struct_definition += "]\n\n"

        return struct_definition

def parse_file(binlog_objects_path:pathlib.Path)->list:
    """" Checks a Binlog Objects file and Returns an item List which can be dumped to a file"""
    item_list = []
    block_comment_started = False
    struct_header_started = False

    # Define pattern
    define_pattern = r"#define\s+(\w+)\s+(0x\S+|\d+)\s+(\/\*\s+(.*)\s+\*\/)?"
    block_comment_pattern = r"\|\s*(.*)"
    struct_entry_pattern = r"\s+(\w+)\s+(\w+)\[?(\d+)?\]?;\s+(\/\*\s+(.*)\s+\*\/)?"
    struct_end_pattern = r"\s*}\s*(.*);"
    struct_embedded_elements = 0

    with open(binlog_objects_path, encoding="utf-8") as file_object:
        for line in file_object:
            match_def = re.match(define_pattern, line)
            if match_def:
                # Store defines in list
                item_list.append(Define(match_def.group(1), match_def.group(2), match_def.group(4)))

            # Check for block comments
            if line.startswith("/*") and not "*/" in line:
                block_comment_started = True

            if block_comment_started:
                match_comment = re.match(block_comment_pattern, line)
                if match_comment:
                    item_list.append(BlockComment(match_comment.group(1)))

            if block_comment_started and "*/" in line:
                block_comment_started = False

            # Check for structures
            if line.startswith("typedef struct"):
                struct_header_started = True
                struct_object = Struct()

            if "{" in line:
                struct_embedded_elements += 1

            if "}" in line:
                struct_embedded_elements -= 1

            if struct_header_started:
                # Only top level elements in structs can be parsed
                if struct_embedded_elements == 1:
                    match = re.match(struct_entry_pattern, line)
                    if match:
                        struct_object.add_entry(struct_type = match.group(1), name=match.group(2),
                                                arr_size=match.group(3), comment=match.group(5))

                if struct_embedded_elements == 0:
                    match = re.match(struct_end_pattern, line)
                    if match:
                        # more then one struct definition possible
                        struct_names = match.group(1).split(",")
                        for struct_name in struct_names:
                            struct_object.name = struct_name
                            item_list.append(struct_object)
                            struct_object = copy.deepcopy(struct_object)
                        struct_header_started = False

    return item_list


def write_ctypes_python_file(file_path:pathlib.Path, item_list:list):
    """ Writes all constants and structures to a given python file. Attention: The file will be overwritten.

    Keyword Arguments:
        file_path:      File output path for the python file
        item_list:      List of items to be written to the file (expected: every object has a __str__() method)
    """
    string_output = ""

    last_entry = None
    for entry in item_list:
        if not isinstance(last_entry, BlockComment) and isinstance(entry, BlockComment):
            string_output += "\n"

        if isinstance(last_entry, Define) and isinstance(entry, Struct):
            string_output += "\n"

        string_output += str(entry)
        last_entry = entry

    lines = []
    if file_path.exists():
        with open(file_path, mode="r", encoding="utf-8") as file_object:
            lines = file_object.readlines()

    with open(file_path, mode="w", encoding="utf-8") as file_object:
        for line in lines:
            if not line.startswith("# INSERTMARKER"):
                file_object.write(line)
            else:
                file_object.write("# INSERTMARKER \n")
                break

        file_object.write(string_output)

if __name__ == "__main__":
    FILE = pathlib.Path(r"d:\dev\Binlog\CANoe17SP3\BinLog_External\binlog_5.7.15.0\Include\binlog_objects.h")
    FILE_OUTPUT = pathlib.Path(__file__).parents[0].joinpath("binlog_objects_converted.py")
    ITEMS = parse_file(FILE)
    write_ctypes_python_file(FILE_OUTPUT, ITEMS)
