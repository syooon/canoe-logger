"""
    This module defines the function prototypes of the binlog.h with python ctypes library.

    Copyright (c) 2023 by Vector Informatik GmbH.     All rights reserved.

    This software is copyright protected and proprietary to Vector Informatik GmbH.
    Vector Informatik GmbH grants to you only those rights as set out in the license conditions.
    All other rights remain with Vector Informatik GmbH.

    It is using python ctypes library https://docs.python.org/3/library/ctypes.html to interact with the
    binlog.dll provided by Vector Informatik (https://www.vector.com/de/de/). The C structures of the BLF file are
    implemented as Python Class (derived from ctypes.Structure) in order to access the memory content.

"""
import ctypes
import pathlib

# Expect binlog.dll in same folder like python file
BINLOGPATH = pathlib.Path(__file__).parents[0].joinpath("Libs\\Win64\\binlog.dll")

# Load DLL into memory
binlog = ctypes.WinDLL (str(BINLOGPATH))

pyCreateFileW = binlog.BLCreateFileW
pyCreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
pyCreateFileW.restype = ctypes.c_void_p

pyCloseHandle = binlog.BLCloseHandle
pyCloseHandle.argtypes = [ctypes.c_void_p]
pyCloseHandle.restype = ctypes.c_int32

pyGetFileStatistics = binlog.BLGetFileStatistics
pyGetFileStatistics.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pyGetFileStatistics.restype = ctypes.c_int32

pyGetFileStatisticsEx = binlog.BLGetFileStatisticsEx
pyGetFileStatisticsEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pyGetFileStatisticsEx.restype = ctypes.c_int32

pyPeekObject = binlog.BLPeekObject
pyPeekObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pyPeekObject.restype = ctypes.c_int32

pySkipObject = binlog.BLSkipObject
pySkipObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pySkipObject.restype = ctypes.c_int32

pyReadObjectsecure = binlog.BLReadObjectSecure
pyReadObjectsecure.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
pyReadObjectsecure.restype = ctypes.c_int32

pyFreeObject = binlog.BLFreeObject
pyFreeObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pyFreeObject.restype = ctypes.c_int32

pySetApplication = binlog.BLSetApplication
pySetApplication.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_ubyte,  ctypes.c_ubyte, ctypes.c_ubyte]
pySetApplication.restype = ctypes.c_int32

pySetWriteOptions = binlog.BLSetWriteOptions
pySetWriteOptions.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
pySetWriteOptions.restypes = ctypes.c_int32

pyWriteObject = binlog.BLWriteObject
pyWriteObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pyWriteObject.restype = ctypes.c_int32

pySetMeasurementStartTime = binlog.BLSetMeasurementStartTime
pySetMeasurementStartTime.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
pySetMeasurementStartTime.restype = ctypes.c_int32
