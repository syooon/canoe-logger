import ctypes


class BinLogLib:
    def __init__(self, binlog: ctypes.CDLL):
        self.CreateFileW = self.__setup_CreateFileW(binlog)
        self.CloseHandle = self.__setup_CloseHandle(binlog)
        self.GetFileStatistics = self.__setup_GetFileStatistics(binlog)
        self.GetFileStatisticsEx = self.__setup_GetFileStatisticsEx(binlog)
        self.ReadObjectsecure = self.__setup_ReadObjectsecure(binlog)
        self.PeekObject = self.__setup_PeekObject(binlog)
        self.SkipObject = self.__setup_SkipObject(binlog)
        self.FreeObject = self.__setup_FreeObject(binlog)
        self.SetApplication = self.__setup_SetApplication(binlog)
        self.SetWriteOptions = self.__setup_SetWriteOptions(binlog)
        self.WriteObject = self.__setup_WriteObject(binlog)
        self.SetMeasurementStartTime = self.__setup_SetMeasurementStartTime(binlog)

    def __setup_CreateFileW(self, binlog: ctypes.CDLL):
        CreateFileW = binlog.BLCreateFileW
        CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        CreateFileW.restype = ctypes.c_void_p
        return CreateFileW

    def __setup_CloseHandle(self, binlog: ctypes.CDLL):
        CloseHandle = binlog.BLCloseHandle
        CloseHandle.argtypes = [ctypes.c_void_p]
        CloseHandle.restype = ctypes.c_int32
        return CloseHandle

    def __setup_GetFileStatistics(self, binlog: ctypes.CDLL):
        GetFileStatistics = binlog.BLGetFileStatistics
        GetFileStatistics.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        GetFileStatistics.restype = ctypes.c_int32
        return GetFileStatistics

    def __setup_GetFileStatisticsEx(self, binlog: ctypes.CDLL):
        GetFileStatisticsEx = binlog.BLGetFileStatisticsEx
        GetFileStatisticsEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        GetFileStatisticsEx.restype = ctypes.c_int32
        return GetFileStatisticsEx

    def __setup_PeekObject(self, binlog: ctypes.CDLL):
        PeekObject = binlog.BLPeekObject
        PeekObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        PeekObject.restype = ctypes.c_int32
        return PeekObject

    def __setup_SkipObject(self, binlog: ctypes.CDLL):
        SkipObject = binlog.BLSkipObject
        SkipObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        SkipObject.restype = ctypes.c_int32
        return SkipObject

    def __setup_ReadObjectsecure(self, binlog: ctypes.CDLL):
        ReadObjectsecure = binlog.BLReadObjectSecure
        ReadObjectsecure.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        ReadObjectsecure.restype = ctypes.c_int32
        return ReadObjectsecure

    def __setup_FreeObject(self, binlog: ctypes.CDLL):
        FreeObject = binlog.BLFreeObject
        FreeObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        FreeObject.restype = ctypes.c_int32
        return FreeObject

    def __setup_SetApplication(self, binlog: ctypes.CDLL):
        SetApplication = binlog.BLSetApplication
        SetApplication.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ubyte,
            ctypes.c_ubyte,
            ctypes.c_ubyte,
            ctypes.c_ubyte,
        ]
        SetApplication.restype = ctypes.c_int32
        return SetApplication

    def __setup_SetWriteOptions(self, binlog: ctypes.CDLL):
        SetWriteOptions = binlog.BLSetWriteOptions
        SetWriteOptions.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        SetWriteOptions.restypes = ctypes.c_int32
        return SetWriteOptions

    def __setup_WriteObject(self, binlog: ctypes.CDLL):
        WriteObject = binlog.BLWriteObject
        WriteObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        WriteObject.restype = ctypes.c_int32
        return WriteObject

    def __setup_SetMeasurementStartTime(self, binlog: ctypes.CDLL):
        SetMeasurementStartTime = binlog.BLSetMeasurementStartTime
        SetMeasurementStartTime.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        SetMeasurementStartTime.restype = ctypes.c_int32
        return SetMeasurementStartTime
