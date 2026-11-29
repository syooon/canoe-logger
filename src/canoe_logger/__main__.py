import csv
import ctypes
import datetime
import heapq
import re
import struct
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    Final,
    Iterable,
    Iterator,
    NamedTuple,
    Protocol,
    TypeVar,
)

import canoe_logger.binlog_objects as bl_objs
from canoe_logger import log_info
from canoe_logger.binlog_lib import BinLogLib

# import canoe_logger.log_info as CsvLogInfo
from canoe_logger.log_info import CsvLogInfo

BL_FUNC_RESULT_FAIL: Final[int] = 0

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
GENERIC_EXECUTE = 0x20000000
GENERIC_ALL = 0x10000000

NULLPTR = 0xFFFFFFFFFFFFFFFF


EXTENED_CAN_FLAG: Final[int] = 0x80000000
BRS_FLAG: Final[int] = 0x00002000
ESI_FLAG: Final[int] = 0x00004000
FLAGS_EXT_DIR: Final[int] = 0x0010

pattern = (
    r"(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2}) "
    r"(?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})\.(?P<msec>\d{3})"
)


def is_null_or_whitespace(s):
    return s is None or str(s).strip() == ""


class CsvTypedDictReader:
    def __init__(self, file, info_type: type):
        self.file = file
        self.info_type = info_type
        self.converters = self._auto_converters()

    def _auto_converters(self) -> dict[str, Callable[[str], object]]:
        conv: dict[str, Callable[[str], object]] = {}
        for key, typ in self.info_type.__annotations__.items():
            if typ is int:
                conv[key] = int
            elif typ is float:
                conv[key] = float
            elif typ is Decimal:
                conv[key] = Decimal
            elif typ is str:
                conv[key] = str
            else:
                conv[key] = lambda x: x
        return conv

    def __iter__(self):
        reader = csv.DictReader(self.file)
        conv = self.converters
        for row in reader:
            converted = {key: conv[key](value) for key, value in row.items()}
            yield self.info_type(**converted)


class BitFieldUtilBase:
    bit_width = None  # 継承側で指定する

    @classmethod
    def register(cls, field):
        pos, width = field.value
        cls._fields[field] = (pos, width)

    @classmethod
    def pack(cls, values):
        v = 0
        for field, val in values.items():
            pos, width = cls._fields[field]
            mask = (1 << width) - 1
            v &= ~(mask << pos)
            v |= (val & mask) << pos

        # ★ ここが共通化のポイント
        return v & ((1 << cls.bit_width) - 1)

    @classmethod
    def unpack(cls, value, fields):
        out = {}
        for field in fields:
            pos, width = cls._fields[field]
            mask = (1 << width) - 1
            out[field] = (value >> pos) & mask
        return out


class BitFieldBase:
    bit_width = None  # 継承側で指定する
    _fields = {}

    @classmethod
    def register(cls, field):
        pos, width = field.value
        cls._fields[field] = (pos, width)

    @classmethod
    def pack(cls, values):
        v = 0
        for field, val in values.items():
            pos, width = cls._fields[field]
            mask = (1 << width) - 1
            v &= ~(mask << pos)
            v |= (val & mask) << pos

        # ★ ここが共通化のポイント
        return v & ((1 << cls.bit_width) - 1)

    @classmethod
    def unpack(cls, value, fields):
        out = {}
        for field in fields:
            pos, width = cls._fields[field]
            mask = (1 << width) - 1
            out[field] = (value >> pos) & mask
        return out


class BitField8(BitFieldBase):
    bit_width = 8


class BitField16(BitFieldBase):
    bit_width = 16


class BitField32(BitFieldBase):
    bit_width = 32


class CANFlagField(Enum):
    DIR = (0, 4)
    NERR = (5, 1)
    WU = (6, 1)
    RTR = (7, 1)


class EthernetPhyStatusFlagField(Enum):
    PHY_STATE = (0, 1)
    PHY_EVENT = (1, 1)
    HADWARE_CHANNEL = (2, 1)


class CANFDFlagField(Enum):
    # Classic CAN flags
    NERR = (2, 1)  # Single-wire CAN error
    WU = (3, 1)  # Wake-up frame
    RTR = (4, 1)  # RTR frame (CAN only)
    TX_ACK = (6, 1)  # Tx Acknowledge
    TX_REQ = (7, 1)  # Tx Request

    # CAN FD specific flags
    SRR = (9, 1)
    R0 = (10, 1)
    R1 = (11, 1)
    FDF = (12, 1)  # CAN FD frame
    BRS = (13, 1)  # Bit Rate Switch
    ESI = (14, 1)  # Error State Indicator

    # Burst / Single-shot
    BURST = (17, 1)  # Frame is part of a burst
    SINGLE_SHOT = (18, 1)  # Single-shot mode failure
    SINGLE_SHOT_REASON = (19, 1)  # 0=arbitration lost, 1=frame disturbed


class CRCFlagField(Enum):
    CRC = (0, 21)  # Bits 0–20 (21 bits)
    RESERVED = (21, 6)  # Bits 21–26 (6 bits, must be 0)
    STUFF_COUNT = (27, 3)  # Bits 27–29 (3 bits)
    STUFF_COUNT_PARITY = (30, 1)  # Bit 30 (1 bit)
    ISO_FORMAT = (31, 1)  # Bit 31 (1 bit)


class BitTimingCfgField(Enum):
    QUARTZ_FREQ_MHZ = (0, 8)  # Bits 0–7
    PRESCALER = (8, 8)  # Bits 8–15
    TQ_PER_BIT = (16, 8)  # Bits 16–23
    SAMPLING_POINT_PERCENT = (24, 8)  # Bits 24–31


class ExtBTFlagField(Enum):
    TSEG1_MINUS1 = (0, 8)  # Bits 0–7
    TSEG2_MINUS1 = (8, 8)  # Bits 8–15
    PRESCALER = (16, 12)  # Bits 16–27
    QUARTZ_FREQ = (28, 4)  # Bits 28–31 (enum)


class CANErrorFlagField(Enum):
    SJA1000_ECC_VALID = (0, 1)
    VECTOR_CORE_ERROR_CODE_VALID = (1, 1)
    VECTOR_CORE_ERROR_POSITION_VALID = (2, 1)
    VECTOR_CORE_FRAME_LENGTH_VALID = (3, 1)


class CANECCField(Enum):
    ERROR_CODE = (0, 6)  # Bits 0–5
    ERROR_TYPE = (6, 2)  # Bits 6–7


class CANErrorFlagsExtField(Enum):
    SEGMENT = (0, 5)
    DIRECTION_RX = (5, 1)
    ERROR_CODE = (6, 6)
    EXTENDED_DIRECTION = (12, 2)
    APPLICATION_TX = (14, 1)


class CANHwSyncFlagsField:
    HWSYNC_FLAGS_TX = (0, 1)
    HWSYNC_FLAGS_RX = (1, 1)
    HWSYNC_FLAGS_RX_THIS = (2, 1)


class BitFieldPackerBase:
    total_bits: int = None  # 継承側で指定

    @classmethod
    def pack(cls, value: int, bit_spec: tuple[int, int]) -> int:
        bit_pos, bit_len = bit_spec
        mask = (1 << bit_len) - 1
        packed = (value & mask) << bit_pos
        return packed & ((1 << cls.total_bits) - 1)

    @classmethod
    def unpack(cls, raw: int, bit_spec: tuple[int, int]) -> int:
        bit_pos, bit_len = bit_spec
        mask = (1 << bit_len) - 1
        return (raw >> bit_pos) & mask

    @classmethod
    def pack_fields(cls, values: Dict[Enum, int]) -> int:
        """Enum → 値 の dict をまとめて pack"""
        raw = 0
        for field, val in values.items():
            raw |= cls.pack(val, field.value)
        return raw & ((1 << cls.total_bits) - 1)

    @classmethod
    def unpack_fields(cls, raw: int, fields: Iterable[Enum]) -> Dict[Enum, int]:
        """複数フィールドをまとめて unpack"""
        out = {}
        for field in fields:
            out[field] = cls.unpack(raw, field.value)
        return out


class BitFieldPacker8(BitFieldPackerBase):
    total_bits = 8


class BitFieldPacker16(BitFieldPackerBase):
    total_bits = 16


class BitFieldPacker32(BitFieldPackerBase):
    total_bits = 32


class CANFlags(BitField8):
    # クラス定義時に自動登録
    for field in CANFlagField:
        BitField8.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CANFlagField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[CANFlagField, int]:
        return cls.unpack(value, list(CANFlagField))


class CANFDFlags(BitField32):
    # ★ クラス定義時に自動で Enum を登録する
    for field in CANFDFlagField:
        BitField32.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CANFDFlagField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(CANFDFlagField))
        return {field.name.lower(): parsed[field] for field in parsed}


class CRCFlags(BitField32):
    # ★ クラス定義時に自動で Enum を登録する
    for field in CRCFlagField:
        BitField32.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CRCFlagField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(CRCFlagField))
        return {field.name.lower(): parsed[field] for field in parsed}


class BitTimingCfgFlags(BitField32):
    # ★ クラス定義時に自動で Enum を登録する
    for field in BitTimingCfgField:
        BitField32.register(field)

    @classmethod
    def pack_flags(cls, values: dict[BitTimingCfgField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(BitTimingCfgField))
        return {field.name.lower(): parsed[field] for field in parsed}


class ExtBTFlags(BitField32):
    # ★ クラス定義時に自動で Enum を登録する
    for field in ExtBTFlagField:
        BitField32.register(field)

    @classmethod
    def pack_flags(cls, values: dict[ExtBTFlagField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(ExtBTFlagField))
        return {field.name.lower(): parsed[field] for field in parsed}


class CANErrorFlags(BitField32):
    for field in CANErrorFlagField:
        BitField32.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CANErrorFlagField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(CANErrorFlagField))
        return {field.name.lower(): parsed[field] for field in parsed}


class CANECCFlags(BitField8):
    for field in CANECCField:
        BitField8.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CANECCField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(CANECCField))
        return {field.name.lower(): parsed[field] for field in parsed}


class CANErrorFlagsExt(BitField16):
    for field in CANErrorFlagsExtField:
        BitField16.register(field)

    @classmethod
    def pack_flags(cls, values: dict[CANErrorFlagsExtField, int]) -> int:
        return cls.pack(values)

    @classmethod
    def unpack_flags(cls, value: int) -> dict[str, int]:
        parsed = cls.unpack(value, list(CANErrorFlagsExtField))
        return {field.name.lower(): parsed[field] for field in parsed}


def cvt_timestamp_blf_to_csv(obj_time_stamp: int, object_flags: int) -> Decimal:
    if object_flags == bl_objs.BL_OBJ_FLAG_TIME_TEN_MICS:
        # 10µs → 秒、小数点以下 6 桁（5 桁目までが有効）
        return (Decimal(obj_time_stamp) / Decimal(100_000)).quantize(Decimal("0.000000"))

    elif object_flags == bl_objs.BL_OBJ_FLAG_TIME_ONE_NANS:
        # 1ns → 秒、小数点以下 9 桁
        return (Decimal(obj_time_stamp) / Decimal(1_000_000_000)).quantize(Decimal("0.000000001"))
    elif object_flags == 0:
        # AppTextなどで例外的に0となることがある
        return (Decimal(obj_time_stamp) / Decimal(1_000_000_000)).quantize(Decimal("0.000000001"))
    else:
        raise ValueError(f"Unknown timestamp flag / {obj_time_stamp} / {object_flags}")


def cvt_timestamp_csv_to_blf_1ns(csv_time_stamp: Decimal) -> int:
    return int((csv_time_stamp * Decimal(1_000_000_000)).to_integral_value())


def split_can_id(mID: int) -> tuple[int, int]:
    """BLF/BINLOG仕様に基づき mID を CAN ID と IDE に分割する"""
    ide = 1 if (mID & 0x80000000) else 0
    id_val = mID & 0x1FFFFFFF  # 29bit CAN ID
    return id_val, ide


def combine_can_id(id_val: int, ide: int) -> int:
    """BLF/BINLOG仕様に基づき CAN ID と IDE から mID を合成する"""
    if ide == 1:
        return id_val | 0x80000000
    return id_val


@dataclass
class ConvertInfo:
    staruct_fields: Any
    cvt_func: Any


class InfoDict(Protocol):
    __annotations__: dict[str, type]


# T = TypeVar("T", bound=InfoDict)
T = TypeVar("T")
U = TypeVar("U")


def parse_can_id(id: int) -> tuple[int, int]:
    return (id - 0x80000000, 1) if (id & 0x80000000) > 0 else (id, 0)


# class Manager(Generic[T, U]):
#     def to_csv_from_blf(data: U) -> T:
#         pass

#     def to_blf_from_csv(data: T) -> U:
#         pass


class CsvLogInfoId(NamedTuple):
    obj_type: int
    sub_id: int


class MultiCsvWriter:
    def __init__(self, config_map: dict, output_dir: Path, flush_threshold: int = 1000):
        """
        config_map = {
            "user": (UserType, Path("user.csv")),
            "order": (OrderType, Path("order.csv")),
        }
        flush_threshold: バッファがこの件数に達したら自動 flush
        """
        self.config_map = config_map
        self.output_dir = output_dir
        self.flush_threshold = flush_threshold

        self.files: dict[Any, Any] = {}
        self.writers: dict[Any, csv.DictWriter] = {}
        self.buffers: dict[Any, list[dict]] = {}

    def __enter__(self):
        for key, (dtype, filename) in self.config_map.items():
            f = open(self.output_dir / filename, "w", newline="", encoding="utf-8")
            writer = csv.DictWriter(f, fieldnames=list(dtype.__annotations__.keys()))
            writer.writeheader()

            self.files[key] = f
            self.writers[key] = writer
            self.buffers[key] = []

        return self

    def __exit__(self, exc_type, exc, tb):
        # 最後に全バッファ flush
        for key in self.buffers:
            self._flush(key)

        # ファイル close
        for f in self.files.values():
            f.close()

    def lazy_writerow(self, key: str, record: dict):
        """レコードをバッファに追加し、閾値に達したら flush"""
        buf = self.buffers[key]
        buf.append(record)

        if len(buf) >= self.flush_threshold:
            self._flush(key)

    def _flush(self, key: str):
        """バッファをまとめて書き込み"""
        buf = self.buffers[key]
        writer = self.writers[key]

        for r in buf:
            writer.writerow(r)

        buf.clear()


class MultiCsvReader:
    def __init__(self, config_map: Dict[str, tuple[Any, Path]], timestamp_key: str = "timestamp"):
        """
        config_map = {
            "user": (UserTypedDict, Path("user.csv")),
            "order": (OrderTypedDict, Path("order.csv")),
            "log": (LogTypedDict, Path("log.csv")),
        }
        """
        self.config_map = config_map
        self.timestamp_key = timestamp_key

        self.files: Dict[str, Any] = {}
        self.readers: Dict[str, Iterator[Dict[str, Any]]] = {}
        self.dtype: Dict[str, Any] = {}  # ★ 修正：dtype を dict で保持
        self.converters: Dict[str, Dict[str, Callable]] = {}  # ★ CSVごとに converter を持つ
        self.heap: list[tuple[Any, str, Dict[str, Any]]] = []

    def __enter__(self):
        for name, (dtype, path) in self.config_map.items():
            f = open(path, "r", newline="", encoding="utf-8")
            reader = csv.DictReader(f)

            self.files[name] = f
            self.readers[name] = reader
            self.dtype[name] = dtype

            # ★ dtype ごとに converter を生成
            self.converters[name] = self._auto_converters(dtype)

            # 最初の1行だけ読み込んでヒープに積む
            try:
                row = next(reader)
                ts = row[self.timestamp_key]
                heapq.heappush(self.heap, (ts, name, row))
            except StopIteration:
                pass

        return self

    def __exit__(self, exc_type, exc, tb):
        for f in self.files.values():
            f.close()

    def __iter__(self):
        return self

    def __next__(self):
        if not self.heap:
            raise StopIteration

        ts, name, row = heapq.heappop(self.heap)

        # 次の行を読み込んでヒープに積む
        try:
            next_row = next(self.readers[name])
            next_ts = next_row[self.timestamp_key]
            heapq.heappush(self.heap, (next_ts, name, next_row))
        except StopIteration:
            pass

        # ★ CSVごとに異なる converter を使う
        conv = self.converters[name]
        converted = {key: conv[key](value) for key, value in row.items()}

        # ★ dtype[name] は TypedDict クラス
        return name, self.dtype[name](**converted)

    def _auto_converters(self, dtype) -> dict[str, Callable[[str], object]]:
        conv: dict[str, Callable[[str], object]] = {}
        for key, typ in dtype.__annotations__.items():
            if typ is int:
                conv[key] = int
            elif typ is float:
                conv[key] = float
            elif typ is Decimal:
                conv[key] = Decimal
            elif typ is str:
                conv[key] = str
            else:
                conv[key] = lambda x: x
        return conv


def make_bl_record_obj_with_header(
    bl_obj_cls,
    bl_obj_type,
    timestamp,
    header_version: int = 1,
):
    result = bl_obj_cls()
    result.mHeader.mBase.mSignature = bl_objs.BL_OBJ_SIGNATURE
    result.mHeader.mBase.mHeaderSize = ctypes.sizeof(result.mHeader)
    result.mHeader.mBase.mHeaderVersion = header_version
    result.mHeader.mBase.mObjectSize = ctypes.sizeof(bl_obj_cls)
    result.mHeader.mBase.mObjectType = bl_obj_type
    result.mHeader.mObjectFlags = bl_objs.BL_OBJ_FLAG_TIME_ONE_NANS
    result.mHeader.mObjectTimeStamp = cvt_timestamp_csv_to_blf_1ns(timestamp)

    return result


class Manager:
    BL_OBJ_TYPE: int
    BL_OBJ_CLS: type
    CSV_INFO_CLS: type
    ID_TEXT: str

    def convert_blf_to_csv(self, data):
        raise NotImplementedError

    def get_blf_to_csv_cvt_info_map(self):
        return {self.BL_OBJ_TYPE: (self.BL_OBJ_CLS, self.CSV_INFO_CLS, self.convert_blf_to_csv)}

    def get_blf_to_csv_file_info_map(self):
        raise NotImplementedError


class Manager_CAN_MESSAGE(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_MESSAGE
    BL_OBJ_CLS = bl_objs.VBLCANMessage
    CSV_INFO_CLS = CsvLogInfo.CANMessage
    ID_TEXT = "CAN_MESSAGE"

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANMessage) -> tuple[CsvLogInfoId, CsvLogInfo.CANMessage]:
        id_val, ide = split_can_id(mID=data.mID)
        joined_data = " ".join([f"{data.mData[i]:02x}" for i in range(data.mDLC)])
        flags_map = BitFieldPacker8.unpack_fields(data.mFlags, CANFlagField)

        return (
            CsvLogInfoId(bl_objs.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "dir": flags_map[CANFlagField.DIR],
                "id": f"{id_val:x}",
                "ide": ide,
                "dlc": str(data.mDLC),
                "data": joined_data,
                "rtr": flags_map[CANFlagField.RTR],
                "wu": flags_map[CANFlagField.WU],
                "nerr": flags_map[CANFlagField.NERR],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANMessage) -> bl_objs.VBLCANMessage:
        flags = BitFieldPacker8.pack_fields(
            {
                CANFlagField.DIR: data["dir"],
                CANFlagField.RTR: data["rtr"],
                CANFlagField.WU: data["wu"],
                CANFlagField.NERR: data["nerr"],
            }
        )

        result = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        result.mChannel = data["channel"]
        result.mFlags = flags
        result.mDLC = data["dlc"]
        result.mID = combine_can_id(int(data["id"], 16), data["ide"])

        if not is_null_or_whitespace(data["data"]):
            for idx, item in enumerate(data["data"].split(" ")):
                result.mData[idx] = int(item, 16)

        return result


class Manager_CAN_ERROR(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_ERROR
    ID_TEXT = "CAN_ERROR"
    BL_OBJ_CLS = bl_objs.VBLCANErrorFrame
    CSV_INFO_CLS = CsvLogInfo.CANErrorFrame

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANErrorFrame) -> tuple[CsvLogInfoId, CsvLogInfo.CANErrorFrame]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "length": data.mLength,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANErrorFrame) -> bl_objs.VBLCANErrorFrame:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANErrorFrame = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign simple fields ---
        result.mChannel = data["channel"]
        result.mLength = data["length"]

        # No other fields exist for CAN Overload Frame
        return result


class Manager_CAN_OVERLOAD(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_OVERLOAD
    ID_TEXT = "CAN_OVERLOAD"
    BL_OBJ_CLS = bl_objs.VBLCANOverloadFrame
    CSV_INFO_CLS = CsvLogInfo.CANOverloadFrame

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANOverloadFrame) -> tuple[CsvLogInfoId, CsvLogInfo.CANOverloadFrame]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANOverloadFrame) -> bl_objs.VBLCANOverloadFrame:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANOverloadFrame = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign simple fields ---
        result.mChannel = data["channel"]

        # No other fields exist for CAN Overload Frame
        return result


class Manager_CAN_STATISTIC(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_STATISTIC
    ID_TEXT = "CAN_STATISTIC"
    BL_OBJ_CLS = bl_objs.VBLCANDriverStatistic
    CSV_INFO_CLS = CsvLogInfo.CANDriverStatistic

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANDriverStatistic) -> tuple[CsvLogInfoId, CsvLogInfo.CANDriverStatistic]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "standard_data_frames": data.mStandardDataFrames,
                "extended_data_frames": data.mExtendedDataFrames,
                "standard_remote_frames": data.mStandardRemoteFrames,
                "extended_remote_frames": data.mExtendedRemoteFrames,
                "error_frames": data.mErrorFrames,
                "overload_frames": data.mOverloadFrames,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANDriverStatistic) -> bl_objs.VBLCANDriverStatistic:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANDriverStatistic = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign fields (BLF spec) ---
        result.mChannel = data["channel"]
        result.mStandardDataFrames = data["standard_data_frames"]
        result.mExtendedDataFrames = data["extended_data_frames"]
        result.mStandardRemoteFrames = data["standard_remote_frames"]
        result.mExtendedRemoteFrames = data["extended_remote_frames"]
        result.mErrorFrames = data["error_frames"]
        result.mOverloadFrames = data["overload_frames"]

        return result


class Manager_ENV_INTEGER(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ENV_INTEGER
    ID_TEXT = "ENV_INTEGER"
    BL_OBJ_CLS = bl_objs.VBLEnvironmentVariable
    CSV_INFO_CLS = CsvLogInfo.EnvironmentVariable

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEnvironmentVariable) -> tuple[CsvLogInfoId, CsvLogInfo.EnvironmentVariable]:
        raw = ctypes.string_at(data.mData, data.mDataLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "name": ctypes.string_at(data.mName, data.mNameLength).decode("utf-8"),
                "data_length": data.mDataLength,
                "data": struct.unpack("<I", raw)[0],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EnvironmentVariable) -> bl_objs.VBLEnvironmentVariable:
        result: bl_objs.VBLEnvironmentVariable = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        name_bytes = data["name"].encode("utf-8")
        result.mName = ctypes.c_char_p(name_bytes)
        result.mNameLength = len(name_bytes)

        data_bytes = struct.pack("<I", int(data["data"]))
        result.mDataLength = len(data_bytes)
        buf = (ctypes.c_uint8 * result.mDataLength)(*data_bytes)
        result.mData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))
        result.mHeader.mBase.mObjectSize += result.mNameLength + result.mDataLength

        return result


class Manager_ENV_DOUBLE(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ENV_DOUBLE
    ID_TEXT = "ENV_DOUBLE"
    BL_OBJ_CLS = bl_objs.VBLEnvironmentVariable
    CSV_INFO_CLS = CsvLogInfo.EnvironmentVariable

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEnvironmentVariable) -> tuple[CsvLogInfoId, CsvLogInfo.EnvironmentVariable]:
        raw = ctypes.string_at(data.mData, data.mDataLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "name": ctypes.string_at(data.mName, data.mNameLength).decode("utf-8"),
                "data_length": data.mDataLength,
                "data": struct.unpack("<d", raw)[0],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EnvironmentVariable) -> bl_objs.VBLEnvironmentVariable:
        result: bl_objs.VBLEnvironmentVariable = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        name_bytes = data["name"].encode("utf-8")
        result.mName = ctypes.c_char_p(name_bytes)
        result.mNameLength = len(name_bytes)

        data_bytes = struct.pack("<d", int(data["data"]))
        result.mDataLength = len(data_bytes)
        buf = (ctypes.c_uint8 * result.mDataLength)(*data_bytes)
        result.mData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))
        result.mHeader.mBase.mObjectSize += result.mNameLength + result.mDataLength

        return result


class Manager_ENV_STRING(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ENV_STRING
    ID_TEXT = "ENV_STRING"
    BL_OBJ_CLS = bl_objs.VBLEnvironmentVariable
    CSV_INFO_CLS = CsvLogInfo.EnvironmentVariable

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEnvironmentVariable) -> tuple[CsvLogInfoId, CsvLogInfo.EnvironmentVariable]:
        raw = ctypes.string_at(data.mData, data.mDataLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "name": ctypes.string_at(data.mName, data.mNameLength).decode("utf-8"),
                "data_length": data.mDataLength,
                "data": raw.decode("utf-8"),
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EnvironmentVariable) -> bl_objs.VBLEnvironmentVariable:
        result: bl_objs.VBLEnvironmentVariable = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        name_bytes = data["name"].encode("utf-8")
        result.mName = ctypes.c_char_p(name_bytes)
        result.mNameLength = len(name_bytes)

        data_bytes = data["data"].encode("utf-8")
        result.mDataLength = len(data_bytes)

        buf = (ctypes.c_uint8 * result.mDataLength)(*data_bytes)
        result.mData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))
        result.mHeader.mBase.mObjectSize += result.mNameLength + result.mDataLength

        return result


class Manager_ENV_DATA(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ENV_DATA
    ID_TEXT = "ENV_DATA"
    BL_OBJ_CLS = bl_objs.VBLEnvironmentVariable
    CSV_INFO_CLS = CsvLogInfo.EnvironmentVariable

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEnvironmentVariable) -> tuple[CsvLogInfoId, CsvLogInfo.EnvironmentVariable]:
        # Raw bytes → hex string
        raw_bytes = ctypes.string_at(data.mData, data.mDataLength)
        hex_data = " ".join(f"{b:02x}" for b in raw_bytes)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "name": ctypes.string_at(data.mName, data.mNameLength).decode("utf-8"),
                "data_length": data.mDataLength,
                "data": hex_data,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EnvironmentVariable) -> bl_objs.VBLEnvironmentVariable:
        result: bl_objs.VBLEnvironmentVariable = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Name ---
        name_bytes = data["name"].encode("utf-8")
        result.mName = ctypes.c_char_p(name_bytes)
        result.mNameLength = len(name_bytes)

        # --- Data (hex string → bytes) ---
        if is_null_or_whitespace(data["data"]):
            data_bytes = b""
        else:
            data_bytes = bytes(int(x, 16) for x in data["data"].split())

        result.mDataLength = len(data_bytes)

        buf = (ctypes.c_uint8 * result.mDataLength)(*data_bytes)
        result.mData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mNameLength + result.mDataLength

        return result


class Manager_CAN_DRIVER_ERROR(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_DRIVER_ERROR
    ID_TEXT = "CAN_DRIVER_ERROR"
    BL_OBJ_CLS = bl_objs.VBLCANDriverError
    CSV_INFO_CLS = CsvLogInfo.CANDriverError

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANDriverError) -> tuple[CsvLogInfoId, CsvLogInfo.CANDriverError]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "standard_data_frames": data.mStandardDataFrames,
                "extended_data_frames": data.mExtendedDataFrames,
                "standard_remote_frames": data.mStandardRemoteFrames,
                "extended_remote_frames": data.mExtendedRemoteFrames,
                "error_frames": data.mErrorFrames,
                "overload_frames": data.mOverloadFrames,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANDriverError) -> bl_objs.VBLCANDriverError:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANDriverError = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign fields (BLF spec) ---
        result.mChannel = data["channel"]
        result.mStandardDataFrames = data["standard_data_frames"]
        result.mExtendedDataFrames = data["extended_data_frames"]
        result.mStandardRemoteFrames = data["standard_remote_frames"]
        result.mExtendedRemoteFrames = data["extended_remote_frames"]
        result.mErrorFrames = data["error_frames"]
        result.mOverloadFrames = data["overload_frames"]

        return result


class Manager_CAN_DRIVER_SYNC(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_DRIVER_SYNC
    ID_TEXT = "CAN_DRIVER_SYNC"
    BL_OBJ_CLS = bl_objs.VBLCANDriverHwSync
    CSV_INFO_CLS = CsvLogInfo.CANDriverHwSync

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANDriverHwSync) -> tuple[CsvLogInfoId, CsvLogInfo.CANDriverHwSync]:
        flags_map = BitFieldPacker8.unpack_fields(data.mFlags, CANHwSyncFlagsField)
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "hwsync_flags_tx": flags_map[CANHwSyncFlagsField.HWSYNC_FLAGS_TX],
                "hwsync_flags_rx": flags_map[CANHwSyncFlagsField.HWSYNC_FLAGS_RX],
                "hwsync_flags_rx_this": flags_map[CANHwSyncFlagsField.HWSYNC_FLAGS_RX_THIS],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANDriverHwSync) -> bl_objs.VBLCANDriverHwSync:
        flags = BitFieldPacker8.pack_fields(
            {
                CANHwSyncFlagsField.HWSYNC_FLAGS_TX: data["hwsync_flags_tx"],
                CANHwSyncFlagsField.HWSYNC_FLAGS_RX: data["hwsync_flags_rx"],
                CANHwSyncFlagsField.HWSYNC_FLAGS_RX_THIS: data["hwsync_flags_rx_this"],
            }
        )

        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANDriverHwSync = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign fields (BLF spec) ---
        result.mChannel = data["channel"]
        result.mFlags = flags

        return result


class Manager_APP_TEXT(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_APP_TEXT
    ID_TEXT = "APP_TEXT"
    BL_OBJ_CLS = bl_objs.VBLAppText
    CSV_INFO_CLS = CsvLogInfo.AppText

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLAppText) -> tuple[CsvLogInfoId, CsvLogInfo.AppText]:
        raw = ctypes.string_at(data.mText, data.mTextLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "source": data.mSource,
                "text_length": data.mTextLength,
                "text": raw.decode("utf-8"),
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.AppText) -> bl_objs.VBLAppText:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLAppText = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Source ---
        result.mSource = data["source"]

        # --- Text (UTF-8) ---
        text_bytes = data["text"].encode("utf-8")
        result.mTextLength = len(text_bytes)

        buf = (ctypes.c_uint8 * result.mTextLength)(*text_bytes)
        result.mText = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mTextLength

        return result


class Manager_ETHERNET_FRAME(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_FRAME
    ID_TEXT = "ETHERNET_FRAME"
    BL_OBJ_CLS = bl_objs.VBLEthernetFrame
    CSV_INFO_CLS = CsvLogInfo.EthernetFrame

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetFrame) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetFrame]:
        # ペイロードを読み取る
        payload = " ".join(["{:02x}".format(data.mPayLoad[i]) for i in range(data.mPayLoadLength)])

        # MACアドレスを文字列化
        src_mac = ":".join(f"{b:02X}" for b in data.mSourceAddress)
        dst_mac = ":".join(f"{b:02X}" for b in data.mDestinationAddress)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "source_address": src_mac,
                "destination_address": dst_mac,
                "dir": data.mDir,
                "eth_type": f"{data.mType:04x}",
                "tpid": data.mTPID,
                "tci": data.mTCI,
                "payload_length": data.mPayLoadLength,
                "payload": payload,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetFrame) -> bl_objs.VBLEthernetFrame:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLEthernetFrame = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Channel ---
        result.mChannel = data["channel"]

        # --- Source MAC ---
        src_bytes = [int(x, 16) for x in data["source_address"].split(":")]
        for i in range(6):
            result.mSourceAddress[i] = src_bytes[i]

        # --- Destination MAC ---
        dst_bytes = [int(x, 16) for x in data["destination_address"].split(":")]
        for i in range(6):
            result.mDestinationAddress[i] = dst_bytes[i]

        # --- Direction ---
        result.mDir = data["dir"]

        # --- EtherType (hex string → uint16) ---
        result.mType = int(data["eth_type"], 16)

        # --- VLAN TPID / TCI ---
        result.mTPID = data["tpid"]
        result.mTCI = data["tci"]

        # --- Payload (hex string → bytes) ---
        if is_null_or_whitespace(data["payload"]):
            payload_bytes = b""
        else:
            payload_bytes = bytes(int(x, 16) for x in data["payload"].split())

        result.mPayLoadLength = len(payload_bytes)

        # Create ctypes buffer
        buf = (ctypes.c_uint8 * result.mPayLoadLength)(*payload_bytes)
        result.mPayLoad = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size (payload is variable length) ---
        result.mHeader.mBase.mObjectSize += result.mPayLoadLength

        return result


class Manager_SYS_VARIABLE(Manager):
    BL_OBJ_TYPE: int = bl_objs.BL_OBJ_TYPE_SYS_VARIABLE
    BL_OBJ_CLS = bl_objs.VBLSystemVariable
    CSV_INFO_CLS = CsvLogInfo.SystemVariable
    ID_TEXT: Final[str] = "SYS_VARIABLE"

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(
        self,
        data: bl_objs.VBLSystemVariable,
    ) -> tuple[CsvLogInfoId, CsvLogInfo.SystemVariable]:
        # 共通情報
        sys_var_type = data.mType
        raw = ctypes.string_at(data.mData, data.mDataLength)
        name = ctypes.string_at(data.mName, data.mNameLength).decode("utf-8")

        # ======== DOUBLE (8 bytes) ========
        if sys_var_type == bl_objs.BL_SYSVAR_TYPE_DOUBLE:
            value = struct.unpack("<d", raw)[0]
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_DOUBLE)

        # ======== STRING (UTF-8) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_STRING:
            value = raw.decode("utf-8")
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_STRING)

        # ======== LONG (32bit) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONG:
            if data.mRepresentation == 0:
                value = struct.unpack("<i", raw)[0]
            else:
                value = struct.unpack("<I", raw)[0]

            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_LONG)

        # ======== DOUBLEARRAY (8 bytes × N) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_DOUBLEARRAY:
            count = data.mDataLength // 8
            # value = " ".join(list(struct.unpack("<" + "d" * count, raw)))
            value = " ".join([str(item) for item in struct.unpack("<" + "d" * count, raw)])
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_DOUBLEARRAY)

        # ======== LONGARRAY (4 bytes × N) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONGARRAY:
            count = data.mDataLength // 4
            if data.mRepresentation == 0:
                value = " ".join([str(item) for item in struct.unpack("<" + "i" * count, raw)])
            else:
                value = " ".join([str(item) for item in struct.unpack("<" + "I" * count, raw)])
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_LONGARRAY)

        # ======== LONGLONG (64bit) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONGLONG:
            if data.mRepresentation == 0:
                value = struct.unpack("<q", raw)[0]
            else:
                value = struct.unpack("<Q", raw)[0]
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_LONGLONG)

        # ======== BYTEARRAY (任意バイト列) ========
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_BYTEARRAY:
            byte_arr = " ".join(["{:02x}".format(raw[i]) for i in range(data.mDataLength)])
            # value = raw
            value = byte_arr
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, bl_objs.BL_SYSVAR_TYPE_BYTEARRAY)

        # ======== UNKNOWN ========
        else:
            value = raw
            # log_info_id = LogInfoId(bl_objs.BL_OBJ_TYPE_SYS_VARIABLE, 0)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "sys_var_type": sys_var_type,
                "represention": data.mRepresentation,
                "name_length": data.mNameLength,
                "data_length": data.mDataLength,
                "name": name,
                "data": value,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.SystemVariable) -> bl_objs.VBLSystemVariable:
        result: bl_objs.VBLSystemVariable = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Common fields ---
        result.mType = data["sys_var_type"]
        result.mRepresentation = data["represention"]

        # --- Name (UTF-8) ---
        name_bytes = data["name"].encode("utf-8")
        result.mName = ctypes.c_char_p(name_bytes)
        result.mNameLength = len(name_bytes)

        # --- Data (type-dependent) ---
        sys_var_type = data["sys_var_type"]
        raw_data = data["data"]

        # DOUBLE
        if sys_var_type == bl_objs.BL_SYSVAR_TYPE_DOUBLE:
            value = float(raw_data)
            data_bytes = struct.pack("<d", value)

        # STRING
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_STRING:
            data_bytes = raw_data.encode("utf-8")

        # LONG (signed/unsigned)
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONG:
            value = int(raw_data)
            if data["represention"] == 0:
                data_bytes = struct.pack("<i", value)
            else:
                data_bytes = struct.pack("<I", value)

        # DOUBLEARRAY
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_DOUBLEARRAY:
            items = [float(x) for x in raw_data.split()]
            fmt = "<" + "d" * len(items)
            data_bytes = struct.pack(fmt, *items)

        # LONGARRAY
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONGARRAY:
            items = [int(x) for x in raw_data.split()]
            if data["represention"] == 0:
                fmt = "<" + "i" * len(items)
            else:
                fmt = "<" + "I" * len(items)
            data_bytes = struct.pack(fmt, *items)

        # LONGLONG
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_LONGLONG:
            value = int(raw_data)
            if data["represention"] == 0:
                data_bytes = struct.pack("<q", value)
            else:
                data_bytes = struct.pack("<Q", value)

        # BYTEARRAY (hex string)
        elif sys_var_type == bl_objs.BL_SYSVAR_TYPE_BYTEARRAY:
            if is_null_or_whitespace(raw_data):
                data_bytes = b""
            else:
                data_bytes = bytes(int(x, 16) for x in raw_data.split())

        # UNKNOWN
        else:
            data_bytes = b""

        # --- Assign data ---
        result.mDataLength = len(data_bytes)
        buf = (ctypes.c_uint8 * result.mDataLength)(*data_bytes)
        result.mData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mNameLength + result.mDataLength

        return result


class Manager_CAN_ERROR_EXT(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_ERROR_EXT
    ID_TEXT = "CAN_ERROR_EXT"
    BL_OBJ_CLS = bl_objs.VBLCANErrorFrameExt
    CSV_INFO_CLS = CsvLogInfo.CANErrorFrameExt

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANErrorFrameExt) -> tuple[CsvLogInfoId, CsvLogInfo.CANErrorFrameExt]:
        # --- Bitfield unpack (Enum → int) ---
        # flags_map = CANErrorFlags.unpack_flags(data.mFlags)
        # ecc_map = CANECCFlags.unpack_flags(data.mECC)
        # flags_ext_map = CANErrorFlagsExt.unpack_flags(data.mFlagsExt)
        flags_map = BitFieldPacker32.unpack_fields(data.mFlags)
        ecc_map = BitFieldPacker8.unpack_fields(data.CANECCField)
        flags_ext_map = BitFieldPacker16.unpack_fields(data.mFlagsExt)

        id_val, ide = parse_can_id(data.mID)
        joined_data = " ".join([f"{data.mData[i]:02x}" for i in range(data.mDLC)])

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "channel": data.mChannel,
                "length": data.mLength,
                # --- mFlags ---
                "sja1000_ecc_valid": flags_map[CANErrorFlagField.SJA1000_ECC_VALID],
                "vector_core_error_code_valid": flags_map[CANErrorFlagField.VECTOR_CORE_ERROR_CODE_VALID],
                "vector_core_error_position_valid": flags_map[CANErrorFlagField.VECTOR_CORE_ERROR_POSITION_VALID],
                "vector_core_frame_length_valid": flags_map[CANErrorFlagField.VECTOR_CORE_FRAME_LENGTH_VALID],
                # --- mECC ---
                "ecc_error_code": ecc_map[CANECCField.ERROR_CODE],
                "ecc_error_type": ecc_map[CANECCField.ERROR_TYPE],
                # --- mFlagsExt ---
                "segment": flags_ext_map[CANErrorFlagsExtField.SEGMENT],
                "direction_rx": flags_ext_map[CANErrorFlagsExtField.DIRECTION_RX],
                "error_code": flags_ext_map[CANErrorFlagsExtField.ERROR_CODE],
                "extended_direction": flags_ext_map[CANErrorFlagsExtField.EXTENDED_DIRECTION],
                "application_tx": flags_ext_map[CANErrorFlagsExtField.APPLICATION_TX],
                "position": data.mPosition,
                "dlc": data.mDLC,
                "id": f"{id_val:x}",
                "ide": ide,
                "frame_length_in_ns": data.mFrameLengthInNS,
                "data": joined_data,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANErrorFrameExt) -> bl_objs.VBLCANErrorFrameExt:
        result: bl_objs.VBLCANErrorFrameExt = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        # --- pack (Enum → int) ---
        flags = BitFieldPacker32.pack_fields(
            {
                CANErrorFlagField.SJA1000_ECC_VALID: data["sja1000_ecc_valid"],
                CANErrorFlagField.VECTOR_CORE_ERROR_CODE_VALID: data["vector_core_error_code_valid"],
                CANErrorFlagField.VECTOR_CORE_ERROR_POSITION_VALID: data["vector_core_error_position_valid"],
                CANErrorFlagField.VECTOR_CORE_FRAME_LENGTH_VALID: data["vector_core_frame_length_valid"],
            }
        )

        ecc = BitFieldPacker8.pack_fields(
            {
                CANECCField.ERROR_CODE: data["ecc_error_code"],
                CANECCField.ERROR_TYPE: data["ecc_error_type"],
            }
        )

        flags_ext = BitFieldPacker16.pack_flags(
            {
                CANErrorFlagsExtField.SEGMENT: data["segment"],
                CANErrorFlagsExtField.DIRECTION_RX: data["direction_rx"],
                CANErrorFlagsExtField.ERROR_CODE: data["error_code"],
                CANErrorFlagsExtField.EXTENDED_DIRECTION: data["extended_direction"],
                CANErrorFlagsExtField.APPLICATION_TX: data["application_tx"],
            }
        )

        # --- Assign fields ---
        result.mChannel = data["channel"]
        result.mLength = data["length"]
        result.mFlags = flags
        result.mECC = ecc
        result.mFlagsExt = flags_ext
        result.mPosition = data["position"]
        result.mDLC = data["dlc"]
        result.mFrameLengthInNS = data["frame_length_in_ns"]
        result.mID = combine_can_id(int(data["id"], 16), data["ide"])

        if not is_null_or_whitespace(data["data"]):
            for idx, item in enumerate(data["data"].split(" ")):
                result.mData[idx] = int(item, 16)

        return result


class Manager_CAN_MESSAGE2(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_MESSAGE2
    ID_TEXT = "CAN_MESSAGE2"
    BL_OBJ_CLS = bl_objs.VBLCANMessage2
    CSV_INFO_CLS = CsvLogInfo.CANMessage2

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANMessage2) -> tuple[CsvLogInfoId, CsvLogInfo.CANMessage2]:
        id_val, ide = split_can_id(mID=data.mID)
        joined_data = " ".join([f"{data.mData[i]:02x}" for i in range(data.mDLC)])
        flags_map = BitFieldPacker8.unpack_fields(data.mFlags, CANFlagField)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "dir": flags_map[CANFlagField.DIR],
                "id": f"{id_val:x}",
                "ide": ide,
                "dlc": str(data.mDLC),
                "data": joined_data,
                "rtr": flags_map[CANFlagField.RTR],
                "wu": flags_map[CANFlagField.WU],
                "nerr": flags_map[CANFlagField.NERR],
                "frame_length": data.mFrameLength,
                "bit_count": data.mBitCount,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANMessage2) -> bl_objs.VBLCANMessage2:
        flags = BitFieldPacker8.pack_fields(
            {
                CANFlagField.DIR: data["dir"],
                CANFlagField.RTR: data["rtr"],
                CANFlagField.WU: data["wu"],
                CANFlagField.NERR: data["nerr"],
            }
        )

        result: bl_objs.VBLCANMessage2 = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        result.mChannel = data["channel"]
        result.mFlags = flags
        result.mDLC = data["dlc"]
        result.mID = combine_can_id(int(data["id"], 16), data["ide"])
        result.mFrameLength = data["frame_length"]
        result.mBitCount = data["bit_count"]

        if not is_null_or_whitespace(data["data"]):
            for idx, item in enumerate(data["data"].split(" ")):
                result.mData[idx] = int(item, 16)
        return result


class Manager_CAN_FD_MESSAGE_64(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_FD_MESSAGE_64
    ID_TEXT = "CAN_FD_MESSAGE_64"
    BL_OBJ_CLS = bl_objs.VBLCANFDMessage64
    CSV_INFO_CLS = CsvLogInfo.CANFDMessage64

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANFDMessage64) -> tuple[CsvLogInfoId, CsvLogInfo.CANFDMessage64]:
        id_val, ide = parse_can_id(data.mID)
        joined_data = " ".join([f"{data.mData[i]:02x}" for i in range(data.mDLC)])
        flags_map = BitFieldPacker32.unpack_fields(data.mFlags)
        crc_map = BitFieldPacker32.unpack_fields(data.mCRC)
        btr_cfg_arb_map = BitFieldPacker32.unpack_fields(data.mBtrCfgArb)
        btr_cfg_data_map = BitFieldPacker32.unpack_fields(data.mBtrCfgData)

        if data.mExtDataOffset != 0:
            btr_ext_arb = data.mExtFrameData.mBTRExtArb
            btr_ext_data = data.mExtFrameData.mBTRExtArb

        else:
            btr_ext_arb = 0
            btr_ext_data = 0

        btr_ext_cfg_arb_map = BitFieldPacker32.unpack_fields(btr_ext_arb)
        btr_ext_cfg_data_map = BitFieldPacker32.unpack_fields(btr_ext_data)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "dir": data.mDir,
                "id": f"{id_val:x}",
                "ide": ide,
                "fdf": flags_map[CANFDFlagField.FDF],
                "brs": flags_map[CANFDFlagField.BRS],
                "esi": flags_map[CANFDFlagField.ESI],
                "srr": flags_map[CANFDFlagField.SRR],
                "r0": flags_map[CANFDFlagField.R0],
                "r1": flags_map[CANFDFlagField.R1],
                "rtr": flags_map[CANFDFlagField.RTR],
                "wu": flags_map[CANFDFlagField.WU],
                "nerr": flags_map[CANFDFlagField.NERR],
                "tx_ack": flags_map[CANFDFlagField.TX_ACK],
                "tx_req": flags_map[CANFDFlagField.TX_REQ],
                "is_burst_frame": flags_map[CANFDFlagField.BURST],
                "single_shot_mode": flags_map[CANFDFlagField.SINGLE_SHOT],
                "single_shot_reason": flags_map[CANFDFlagField.SINGLE_SHOT_REASON],
                "dlc": data.mDLC,
                "valid_data_bytes": data.mValidDataBytes,
                "data": joined_data,
                "frame_length": data.mFrameLength,
                "bit_count": data.mBitCount,
                "time_offset_brs_ns": data.mTimeOffsetBrsNs,
                "time_offset_crc_del_ns": data.mTimeOffsetCrcDelNs,
                "crc_val": crc_map[CRCFlagField.CRC],
                "crc_stuff_count_field": crc_map[CRCFlagField.STUFF_COUNT],
                "crc_stuff_count_parity": crc_map[CRCFlagField.STUFF_COUNT_PARITY],
                "crc_iso_format": crc_map[CRCFlagField.ISO_FORMAT],
                "tx_count": data.mTxCount,
                "btr_cfg_arb_quartz_freq_mhz": btr_cfg_arb_map[BitTimingCfgField.QUARTZ_FREQ_MHZ],
                "btr_cfg_arb_prescaler": btr_cfg_arb_map[BitTimingCfgField.PRESCALER],
                "btr_cfg_arb_tq_per_bit": btr_cfg_arb_map[BitTimingCfgField.TQ_PER_BIT],
                "btr_cfg_arb_sampling_point_percent": btr_cfg_arb_map[BitTimingCfgField.SAMPLING_POINT_PERCENT],
                "btr_cfg_data_quartz_freq_mhz": btr_cfg_data_map[BitTimingCfgField.QUARTZ_FREQ_MHZ],
                "btr_cfg_data_prescaler": btr_cfg_data_map[BitTimingCfgField.PRESCALER],
                "btr_cfg_data_tq_per_bit": btr_cfg_data_map[BitTimingCfgField.TQ_PER_BIT],
                "btr_cfg_data_sampling_point_percent": btr_cfg_data_map[BitTimingCfgField.SAMPLING_POINT_PERCENT],
                "ext_data_offset": data.mExtDataOffset,
                "btr_ext_arb_tseg1": btr_ext_cfg_arb_map[ExtBTFlagField.TSEG1_MINUS1],
                "btr_ext_arb_tseg2": btr_ext_cfg_arb_map[ExtBTFlagField.TSEG2_MINUS1],
                "btr_ext_arb_prescaler": btr_ext_cfg_arb_map[ExtBTFlagField.PRESCALER],
                "btr_ext_arb_quartz_freq_enum": btr_ext_cfg_arb_map[ExtBTFlagField.QUARTZ_FREQ],
                "btr_ext_data_tseg1": btr_ext_cfg_data_map[ExtBTFlagField.TSEG1_MINUS1],
                "btr_ext_data_tseg2": btr_ext_cfg_data_map[ExtBTFlagField.TSEG2_MINUS1],
                "btr_ext_data_prescaler": btr_ext_cfg_data_map[ExtBTFlagField.PRESCALER],
                "btr_ext_data_quartz_freq_enum": btr_ext_cfg_data_map[ExtBTFlagField.QUARTZ_FREQ],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANFDMessage64) -> bl_objs.VBLCANFDMessage64:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLCANFDMessage64 = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        # --- Pack CAN FD flags ---
        flags = BitFieldPacker32.pack_fields(
            {
                CANFDFlagField.FDF: data["fdf"],
                CANFDFlagField.BRS: data["brs"],
                CANFDFlagField.ESI: data["esi"],
                CANFDFlagField.SRR: data["srr"],
                CANFDFlagField.R0: data["r0"],
                CANFDFlagField.R1: data["r1"],
                CANFDFlagField.RTR: data["rtr"],
                CANFDFlagField.WU: data["wu"],
                CANFDFlagField.NERR: data["nerr"],
                CANFDFlagField.TX_ACK: data["tx_ack"],
                CANFDFlagField.TX_REQ: data["tx_req"],
                CANFDFlagField.BURST: data["is_burst_frame"],
                CANFDFlagField.SINGLE_SHOT: data["single_shot_mode"],
                CANFDFlagField.SINGLE_SHOT_REASON: data["single_shot_reason"],
            }
        )

        # --- Pack CRC flags ---
        crc_flags = BitFieldPacker32.pack_fields(
            {
                CRCFlagField.CRC: data["crc_val"],
                CRCFlagField.STUFF_COUNT: data["crc_stuff_count_field"],
                CRCFlagField.STUFF_COUNT_PARITY: data["crc_stuff_count_parity"],
                CRCFlagField.ISO_FORMAT: data["crc_iso_format"],
            }
        )

        # --- Pack bit timing (Arbitration/Data) ---
        btr_cfg_arb = BitFieldPacker32.pack_fields(
            {
                BitTimingCfgField.QUARTZ_FREQ_MHZ: data["btr_cfg_arb_quartz_freq_mhz"],
                BitTimingCfgField.PRESCALER: data["btr_cfg_arb_prescaler"],
                BitTimingCfgField.TQ_PER_BIT: data["btr_cfg_arb_tq_per_bit"],
                BitTimingCfgField.SAMPLING_POINT_PERCENT: data["btr_cfg_arb_sampling_point_percent"],
            }
        )

        btr_cfg_data = BitFieldPacker32.pack_fields(
            {
                BitTimingCfgField.QUARTZ_FREQ_MHZ: data["btr_cfg_data_quartz_freq_mhz"],
                BitTimingCfgField.PRESCALER: data["btr_cfg_data_prescaler"],
                BitTimingCfgField.TQ_PER_BIT: data["btr_cfg_data_tq_per_bit"],
                BitTimingCfgField.SAMPLING_POINT_PERCENT: data["btr_cfg_data_sampling_point_percent"],
            }
        )

        # --- Extended bit timing (ISO) ---
        if data["ext_data_offset"] != 0:
            ext_arb = BitFieldPacker32.pack_fields(
                {
                    ExtBTFlagField.TSEG1_MINUS1: data["btr_ext_arb_tseg1"],
                    ExtBTFlagField.TSEG2_MINUS1: data["btr_ext_arb_tseg2"],
                    ExtBTFlagField.PRESCALER: data["btr_ext_arb_prescaler"],
                    ExtBTFlagField.QUARTZ_FREQ: data["btr_ext_arb_quartz_freq_enum"],
                }
            )

            ext_data = BitFieldPacker32.pack_fields(
                {
                    ExtBTFlagField.TSEG1_MINUS1: data["btr_ext_data_tseg1"],
                    ExtBTFlagField.TSEG2_MINUS1: data["btr_ext_data_tseg2"],
                    ExtBTFlagField.PRESCALER: data["btr_ext_data_prescaler"],
                    ExtBTFlagField.QUARTZ_FREQ: data["btr_ext_data_quartz_freq_enum"],
                }
            )

            result.mExtDataOffset = data["ext_data_offset"]
            result.mExtFrameData.mBTRExtArb = ext_arb
            result.mExtFrameData.mBTRExtData = ext_data
        else:
            result.mExtDataOffset = 0

        # --- Assign simple fields ---
        result.mChannel = data["channel"]
        result.mDir = data["dir"]
        result.mFlags = flags
        result.mCRC = crc_flags
        result.mBtrCfgArb = btr_cfg_arb
        result.mBtrCfgData = btr_cfg_data
        result.mDLC = data["dlc"]
        result.mValidDataBytes = data["valid_data_bytes"]
        result.mFrameLength = data["frame_length"]
        result.mBitCount = data["bit_count"]
        result.mTimeOffsetBrsNs = data["time_offset_brs_ns"]
        result.mTimeOffsetCrcDelNs = data["time_offset_crc_del_ns"]
        result.mTxCount = data["tx_count"]

        # --- CAN ID ---
        result.mID = combine_can_id(int(data["id"], 16), data["ide"])

        # --- Data bytes ---
        if not is_null_or_whitespace(data["data"]):
            for idx, item in enumerate(data["data"].split(" ")):
                result.mData[idx] = int(item, 16)

        return result


class Manager_CAN_FD_ERROR_64(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_CAN_FD_ERROR_64
    ID_TEXT = "CAN_FD_ERROR_64"
    BL_OBJ_CLS = bl_objs.VBLCANFDErrorFrame64
    CSV_INFO_CLS = CsvLogInfo.CANFDErrorFrame64

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLCANFDErrorFrame64) -> tuple[CsvLogInfoId, CsvLogInfo.CANFDErrorFrame64]:
        id_val, ide = parse_can_id(data.mID)
        joined_data = " ".join([f"{data.mData[i]:02x}" for i in range(data.mDLC)])

        # --- Bitfield unpack ---
        flags_map = BitFieldPacker32.unpack_fields(data.mFlags)
        crc_map = BitFieldPacker32.unpack_fields(data.mCRC)
        btr_cfg_arb_map = BitFieldPacker32.unpack_fields(data.mBtrCfgArb)
        btr_cfg_data_map = BitFieldPacker32.unpack_fields(data.mBtrCfgData)

        if data.mExtDataOffset != 0:
            btr_ext_arb = data.mExtFrameData.mBTRExtArb
            btr_ext_data = data.mExtFrameData.mBTRExtData
        else:
            btr_ext_arb = 0
            btr_ext_data = 0

        btr_ext_cfg_arb_map = BitFieldPacker32.unpack_fields(btr_ext_arb)
        btr_ext_cfg_data_map = BitFieldPacker32.unpack_fields(btr_ext_data)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "channel": data.mChannel,
                # CAN ID
                "id": f"{id_val:x}",
                "ide": ide,
                # DLC / Data
                "dlc": data.mDLC,
                "valid_data_bytes": data.mValidDataBytes,
                "data": joined_data,
                # Error position
                "error_position": data.mErrorPosition,
                # Frame timing
                "frame_length": data.mFrameLength,
                "time_offset_brs_ns": data.mTimeOffsetBrsNs,
                "time_offset_crc_del_ns": data.mTimeOffsetCrcDelNs,
                # CRC
                "crc_val": crc_map[CRCFlagField.CRC],
                "crc_stuff_count_field": crc_map[CRCFlagField.STUFF_COUNT],
                "crc_stuff_count_parity": crc_map[CRCFlagField.STUFF_COUNT_PARITY],
                "crc_iso_format": crc_map[CRCFlagField.ISO_FORMAT],
                # FD flags (same as CANFDMessage64)
                "fdf": flags_map[CANFDFlagField.FDF],
                "brs": flags_map[CANFDFlagField.BRS],
                "esi": flags_map[CANFDFlagField.ESI],
                "srr": flags_map[CANFDFlagField.SRR],
                "r0": flags_map[CANFDFlagField.R0],
                "r1": flags_map[CANFDFlagField.R1],
                "rtr": flags_map[CANFDFlagField.RTR],
                "wu": flags_map[CANFDFlagField.WU],
                "nerr": flags_map[CANFDFlagField.NERR],
                "tx_ack": flags_map[CANFDFlagField.TX_ACK],
                "tx_req": flags_map[CANFDFlagField.TX_REQ],
                "is_burst_frame": flags_map[CANFDFlagField.BURST],
                "single_shot_mode": flags_map[CANFDFlagField.SINGLE_SHOT],
                "single_shot_reason": flags_map[CANFDFlagField.SINGLE_SHOT_REASON],
                # Arbitration phase bit timing
                "btr_cfg_arb_quartz_freq_mhz": btr_cfg_arb_map[BitTimingCfgField.QUARTZ_FREQ_MHZ],
                "btr_cfg_arb_prescaler": btr_cfg_arb_map[BitTimingCfgField.PRESCALER],
                "btr_cfg_arb_tq_per_bit": btr_cfg_arb_map[BitTimingCfgField.TQ_PER_BIT],
                "btr_cfg_arb_sampling_point_percent": btr_cfg_arb_map[BitTimingCfgField.SAMPLING_POINT_PERCENT],
                # Data phase bit timing
                "btr_cfg_data_quartz_freq_mhz": btr_cfg_data_map[BitTimingCfgField.QUARTZ_FREQ_MHZ],
                "btr_cfg_data_prescaler": btr_cfg_data_map[BitTimingCfgField.PRESCALER],
                "btr_cfg_data_tq_per_bit": btr_cfg_data_map[BitTimingCfgField.TQ_PER_BIT],
                "btr_cfg_data_sampling_point_percent": btr_cfg_data_map[BitTimingCfgField.SAMPLING_POINT_PERCENT],
                # Extended bit timing
                "ext_data_offset": data.mExtDataOffset,
                "btr_ext_arb_tseg1": btr_ext_cfg_arb_map[ExtBTFlagField.TSEG1_MINUS1],
                "btr_ext_arb_tseg2": btr_ext_cfg_arb_map[ExtBTFlagField.TSEG2_MINUS1],
                "btr_ext_arb_prescaler": btr_ext_cfg_arb_map[ExtBTFlagField.PRESCALER],
                "btr_ext_arb_quartz_freq_enum": btr_ext_cfg_arb_map[ExtBTFlagField.QUARTZ_FREQ],
                "btr_ext_data_tseg1": btr_ext_cfg_data_map[ExtBTFlagField.TSEG1_MINUS1],
                "btr_ext_data_tseg2": btr_ext_cfg_data_map[ExtBTFlagField.TSEG2_MINUS1],
                "btr_ext_data_prescaler": btr_ext_cfg_data_map[ExtBTFlagField.PRESCALER],
                "btr_ext_data_quartz_freq_enum": btr_ext_cfg_data_map[ExtBTFlagField.QUARTZ_FREQ],
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.CANFDErrorFrame64) -> bl_objs.VBLCANFDErrorFrame64:
        result: bl_objs.VBLCANFDErrorFrame64 = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        # --- Pack FD flags ---
        flags = BitFieldPacker32.pack_fields(
            {
                CANFDFlagField.FDF: data["fdf"],
                CANFDFlagField.BRS: data["brs"],
                CANFDFlagField.ESI: data["esi"],
                CANFDFlagField.SRR: data["srr"],
                CANFDFlagField.R0: data["r0"],
                CANFDFlagField.R1: data["r1"],
                CANFDFlagField.RTR: data["rtr"],
                CANFDFlagField.WU: data["wu"],
                CANFDFlagField.NERR: data["nerr"],
                CANFDFlagField.TX_ACK: data["tx_ack"],
                CANFDFlagField.TX_REQ: data["tx_req"],
                CANFDFlagField.BURST: data["is_burst_frame"],
                CANFDFlagField.SINGLE_SHOT: data["single_shot_mode"],
                CANFDFlagField.SINGLE_SHOT_REASON: data["single_shot_reason"],
            }
        )

        # --- Pack CRC ---
        crc_flags = BitFieldPacker32.pack_fields(
            {
                CRCFlagField.CRC: data["crc_val"],
                CRCFlagField.STUFF_COUNT: data["crc_stuff_count_field"],
                CRCFlagField.STUFF_COUNT_PARITY: data["crc_stuff_count_parity"],
                CRCFlagField.ISO_FORMAT: data["crc_iso_format"],
            }
        )

        # --- Pack bit timing ---
        btr_cfg_arb = BitFieldPacker32.pack_fields(
            {
                BitTimingCfgField.QUARTZ_FREQ_MHZ: data["btr_cfg_arb_quartz_freq_mhz"],
                BitTimingCfgField.PRESCALER: data["btr_cfg_arb_prescaler"],
                BitTimingCfgField.TQ_PER_BIT: data["btr_cfg_arb_tq_per_bit"],
                BitTimingCfgField.SAMPLING_POINT_PERCENT: data["btr_cfg_arb_sampling_point_percent"],
            }
        )

        btr_cfg_data = BitFieldPacker32.pack_fields(
            {
                BitTimingCfgField.QUARTZ_FREQ_MHZ: data["btr_cfg_data_quartz_freq_mhz"],
                BitTimingCfgField.PRESCALER: data["btr_cfg_data_prescaler"],
                BitTimingCfgField.TQ_PER_BIT: data["btr_cfg_data_tq_per_bit"],
                BitTimingCfgField.SAMPLING_POINT_PERCENT: data["btr_cfg_data_sampling_point_percent"],
            }
        )

        # --- Extended bit timing ---
        if data["ext_data_offset"] != 0:
            ext_arb = BitFieldPacker32.pack_fields(
                {
                    ExtBTFlagField.TSEG1_MINUS1: data["btr_ext_arb_tseg1"],
                    ExtBTFlagField.TSEG2_MINUS1: data["btr_ext_arb_tseg2"],
                    ExtBTFlagField.PRESCALER: data["btr_ext_arb_prescaler"],
                    ExtBTFlagField.QUARTZ_FREQ: data["btr_ext_arb_quartz_freq_enum"],
                }
            )

            ext_data = BitFieldPacker32.pack_fields(
                {
                    ExtBTFlagField.TSEG1_MINUS1: data["btr_ext_data_tseg1"],
                    ExtBTFlagField.TSEG2_MINUS1: data["btr_ext_data_tseg2"],
                    ExtBTFlagField.PRESCALER: data["btr_ext_data_prescaler"],
                    ExtBTFlagField.QUARTZ_FREQ: data["btr_ext_data_quartz_freq_enum"],
                }
            )

            result.mExtDataOffset = data["ext_data_offset"]
            result.mExtFrameData.mBTRExtArb = ext_arb
            result.mExtFrameData.mBTRExtData = ext_data
        else:
            result.mExtDataOffset = 0

        # --- Assign simple fields ---
        result.mChannel = data["channel"]
        result.mFlags = flags
        result.mCRC = crc_flags
        result.mBtrCfgArb = btr_cfg_arb
        result.mBtrCfgData = btr_cfg_data
        result.mDLC = data["dlc"]
        result.mValidDataBytes = data["valid_data_bytes"]
        result.mFrameLength = data["frame_length"]
        result.mErrorPosition = data["error_position"]
        result.mTimeOffsetBrsNs = data["time_offset_brs_ns"]
        result.mTimeOffsetCrcDelNs = data["time_offset_crc_del_ns"]

        # --- CAN ID ---
        result.mID = combine_can_id(int(data["id"], 16), data["ide"])

        # --- Data ---
        if not is_null_or_whitespace(data["data"]):
            for idx, item in enumerate(data["data"].split(" ")):
                result.mData[idx] = int(item, 16)

        return result


class Manager_ETHERNET_STATUS(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_STATUS
    ID_TEXT = "ETHERNET_STATUS"
    BL_OBJ_CLS = bl_objs.VBLEthernetStatus
    CSV_INFO_CLS = CsvLogInfo.EthernetStatus

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetStatus) -> bl_objs.VBLEthernetStatus:
        result: bl_objs.VBLEthernetStatus = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign simple fields ---
        result.mChannel = data["channel"]

        # flags は hex string → int
        result.mFlags = int(data["flags"], 16)

        result.mLinkStatus = data["link_status"]
        result.mEthernetPhy = data["ethernet_phy"]
        result.mDuplex = data["duplex"]
        result.mMdi = data["mdi"]
        result.mConnector = data["connector"]
        result.mClockMode = data["clockMode"]
        result.mPairs = data["pairs"]
        result.mHardwareChannel = data["hardware_channel"]

        result.mBitrate = data["bitrate"]
        result.mLinkUpDuration = data["link_up_duration"]

        return result


class Manager_ETHERNET_STATISTIC(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_STATISTIC
    ID_TEXT = "ETHERNET_STATISTIC"
    BL_OBJ_CLS = bl_objs.VBLEthernetStatistic
    CSV_INFO_CLS = CsvLogInfo.EthernetStatistic

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetStatistic) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetStatistic]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "rcv_ok_hw": data.mRcvOk_HW,
                "xmit_ok_hw": data.mXmitOk_HW,
                "rcv_error_hw": data.mRcvError_HW,
                "xmit_error_hw": data.mXmitError_HW,
                "rcv_bytes_hw": data.mRcvBytes_HW,
                "xmit_bytes_hw": data.mXmitBytes_HW,
                "rcv_no_buffer_hw": data.mRcvNoBuffer_HW,
                "sqi": data.mSQI,
                "hardware_channel": data.mHardwareChannel,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetStatistic) -> bl_objs.VBLEthernetStatistic:
        result: bl_objs.VBLEthernetStatistic = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Assign fields ---
        result.mChannel = data["channel"]
        result.mRcvOk_HW = data["rcv_ok_hw"]
        result.mXmitOk_HW = data["xmit_ok_hw"]
        result.mRcvError_HW = data["rcv_error_hw"]
        result.mXmitError_HW = data["xmit_error_hw"]
        result.mRcvBytes_HW = data["rcv_bytes_hw"]
        result.mXmitBytes_HW = data["xmit_bytes_hw"]
        result.mRcvNoBuffer_HW = data["rcv_no_buffer_hw"]
        result.mSQI = data["sqi"]
        result.mHardwareChannel = data["hardware_channel"]

        return result


class Manager_TRIGGER_CONDITION(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_TRIGGER_CONDITION
    ID_TEXT = "TRIGGER_CONDITION"
    BL_OBJ_CLS = bl_objs.VBLTriggerCondition
    CSV_INFO_CLS = CsvLogInfo.TriggerCondition

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLTriggerCondition) -> tuple[CsvLogInfoId, CsvLogInfo.TriggerCondition]:
        trigger_block_name = ctypes.string_at(data.mTriggerBlockName, data.mTriggerBlockNameLength).decode("utf-8")
        trigger_condition = ctypes.string_at(data.mTriggerCondition, data.mTriggerConditionLength).decode("utf-8")

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "state": data.mState,
                "trigger_block_name_length": data.mTriggerBlockNameLength,
                "trigger_condition_length": data.mTriggerConditionLength,
                "trigger_block_name": trigger_block_name,
                "trigger_condition": trigger_condition,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.TriggerCondition) -> bl_objs.VBLTriggerCondition:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLTriggerCondition = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- State ---
        result.mState = data["state"]

        # --- Trigger Block Name (UTF-8) ---
        block_name_bytes = data["trigger_block_name"].encode("utf-8")
        result.mTriggerBlockNameLength = len(block_name_bytes)

        buf_name = (ctypes.c_uint8 * result.mTriggerBlockNameLength)(*block_name_bytes)
        result.mTriggerBlockName = ctypes.cast(buf_name, ctypes.POINTER(ctypes.c_uint8))

        # --- Trigger Condition (UTF-8) ---
        condition_bytes = data["trigger_condition"].encode("utf-8")
        result.mTriggerConditionLength = len(condition_bytes)

        buf_cond = (ctypes.c_uint8 * result.mTriggerConditionLength)(*condition_bytes)
        result.mTriggerCondition = ctypes.cast(buf_cond, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mTriggerBlockNameLength + result.mTriggerConditionLength

        return result


class Manager_ETHERNET_PHY_STATE(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_PHY_STATE
    BL_OBJ_CLS = bl_objs.VBLEthernetPhyState
    CSV_INFO_CLS = CsvLogInfo.EthernetStatus
    ID_TEXT = "ETHERNET_PHY_STATE"

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetPhyState) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetStatus]:
        flags_map = BitFieldPacker16.unpack_fields(data.mFlags, EthernetPhyStatusFlagField)

        return (
            CsvLogInfoId(bl_objs.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "is_valid_phy_state": flags_map[EthernetPhyStatusFlagField.PHY_STATE],
                "is_valid_phy_event": flags_map[EthernetPhyStatusFlagField.PHY_EVENT],
                "is_valid_hadware_channel": flags_map[EthernetPhyStatusFlagField.HADWARE_CHANNEL],
                "phy_state": data.mPhyState,
                "phy_event": data.mPhyEvent,
                "hadware_channel": data.mHardwareChannel,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetStatus) -> bl_objs.VBLEthernetPhyState:
        # --- Create BLF object with timestamp ---
        result: bl_objs.VBLEthernetPhyState = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Channel ---
        result.mChannel = data["channel"]

        # --- Pack flags (BitFieldPacker16) ---
        flags = BitFieldPacker16.pack_fields(
            {
                EthernetPhyStatusFlagField.PHY_STATE: data["is_valid_phy_state"],
                EthernetPhyStatusFlagField.PHY_EVENT: data["is_valid_phy_event"],
                EthernetPhyStatusFlagField.HADWARE_CHANNEL: data["is_valid_hadware_channel"],
            }
        )
        result.mFlags = flags

        # --- Assign PHY fields ---
        result.mPhyState = data["phy_state"]
        result.mPhyEvent = data["phy_event"]
        result.mHardwareChannel = data["hadware_channel"]

        return result


class Manager_ETHERNET_RX_ERROR(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_RX_ERROR
    ID_TEXT = "ETHERNET_RX_ERROR"
    BL_OBJ_CLS = bl_objs.VBLEthernetRxError
    CSV_INFO_CLS = CsvLogInfo.EthernetRxError

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetRxError) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetRxError]:
        payload = " ".join(f"{data.mPayLoad[i]:02x}" for i in range(data.mPayLoadLength))

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "flags": f"{data.mFlags:04x}",
                "error_code": data.mErrorCode,
                "frame_length": data.mFrameLength,
                "hardware_channel": data.mHardwareChannel,
                "payload_length": data.mPayLoadLength,
                "payload": payload,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetRxError) -> bl_objs.VBLEthernetRxError:
        result: bl_objs.VBLEthernetRxError = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mChannel = data["channel"]
        result.mFlags = int(data["flags"], 16)
        result.mErrorCode = data["error_code"]
        result.mFrameLength = data["frame_length"]
        result.mHardwareChannel = data["hardware_channel"]

        # --- Payload (hex → bytes) ---
        if is_null_or_whitespace(data["payload"]):
            payload_bytes = b""
        else:
            payload_bytes = bytes(int(x, 16) for x in data["payload"].split())

        result.mPayLoadLength = len(payload_bytes)

        buf = (ctypes.c_uint8 * result.mPayLoadLength)(*payload_bytes)
        result.mPayLoad = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mPayLoadLength

        return result


class Manager_ETHERNET_FRAME_EX(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_FRAME_EX
    ID_TEXT = "ETHERNET_FRAME_EX"
    BL_OBJ_CLS = bl_objs.VBLEthernetFrameEx
    CSV_INFO_CLS = CsvLogInfo.EthernetFrameEx

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetFrameEx) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetFrameEx]:
        payload = " ".join(f"{data.mPayLoad[i]:02x}" for i in range(data.mPayLoadLength))
        src_mac = ":".join(f"{b:02X}" for b in data.mSourceAddress)
        dst_mac = ":".join(f"{b:02X}" for b in data.mDestinationAddress)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "channel": data.mChannel,
                "dir": data.mDir,
                "hardware_channel": data.mHardwareChannel,
                "source_address": src_mac,
                "destination_address": dst_mac,
                "eth_type": f"{data.mType:04x}",
                "tpid": data.mTPID,
                "tci": data.mTCI,
                "payload_length": data.mPayLoadLength,
                "payload": payload,
                "frame_length": data.mFrameLength,
                "bit_length": data.mBitLength,
                "fcs": data.mFcs,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetFrameEx) -> bl_objs.VBLEthernetFrameEx:
        result: bl_objs.VBLEthernetFrameEx = make_bl_record_obj_with_header(self.BL_OBJ_CLS, self.BL_OBJ_TYPE, data["timestamp"])

        # --- Basic fields ---
        result.mChannel = data["channel"]
        result.mDir = data["dir"]
        result.mHardwareChannel = data["hardware_channel"]

        # --- MAC addresses ---
        src_bytes = [int(x, 16) for x in data["source_address"].split(":")]
        dst_bytes = [int(x, 16) for x in data["destination_address"].split(":")]

        for i in range(6):
            result.mSourceAddress[i] = src_bytes[i]
            result.mDestinationAddress[i] = dst_bytes[i]

        # --- EtherType / VLAN ---
        result.mType = int(data["eth_type"], 16)
        result.mTPID = data["tpid"]
        result.mTCI = data["tci"]

        # --- Payload ---
        if is_null_or_whitespace(data["payload"]):
            payload_bytes = b""
        else:
            payload_bytes = bytes(int(x, 16) for x in data["payload"].split())

        result.mPayLoadLength = len(payload_bytes)

        buf = (ctypes.c_uint8 * result.mPayLoadLength)(*payload_bytes)
        result.mPayLoad = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Extended fields ---
        result.mFrameLength = data["frame_length"]
        result.mBitLength = data["bit_length"]
        result.mFcs = data["fcs"]

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mPayLoadLength

        return result


class Manager_ETHERNET_FRAME_FORWARDED(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_FRAME_FORWARDED
    ID_TEXT = "ETHERNET_FRAME_FORWARDED"
    BL_OBJ_CLS = bl_objs.VBLEthernetFrameForwarded
    CSV_INFO_CLS = CsvLogInfo.EthernetFrameForwarded

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetFrameForwarded) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetFrameForwarded]:
        payload = " ".join(f"{data.mPayLoad[i]:02x}" for i in range(data.mPayLoadLength))
        src_mac = ":".join(f"{b:02X}" for b in data.mSourceAddress)
        dst_mac = ":".join(f"{b:02X}" for b in data.mDestinationAddress)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "dir": data.mDir,
                "hardware_channel": data.mHardwareChannel,
                "source_address": src_mac,
                "destination_address": dst_mac,
                "eth_type": f"{data.mType:04x}",
                "tpid": data.mTPID,
                "tci": data.mTCI,
                "payload_length": data.mPayLoadLength,
                "payload": payload,
                "frame_length": data.mFrameLength,
                "bit_length": data.mBitLength,
                "fcs": data.mFcs,
                "forwarding_reason": data.mForwardingReason,
                "forwarding_flags": data.mForwardingFlags,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetFrameForwarded) -> bl_objs.VBLEthernetFrameForwarded:
        result: bl_objs.VBLEthernetFrameForwarded = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mChannel = data["channel"]
        result.mDir = data["dir"]
        result.mHardwareChannel = data["hardware_channel"]

        # --- MAC addresses ---
        src_bytes = [int(x, 16) for x in data["source_address"].split(":")]
        dst_bytes = [int(x, 16) for x in data["destination_address"].split(":")]

        for i in range(6):
            result.mSourceAddress[i] = src_bytes[i]
            result.mDestinationAddress[i] = dst_bytes[i]

        # --- EtherType / VLAN ---
        result.mType = int(data["eth_type"], 16)
        result.mTPID = data["tpid"]
        result.mTCI = data["tci"]

        # --- Payload ---
        if is_null_or_whitespace(data["payload"]):
            payload_bytes = b""
        else:
            payload_bytes = bytes(int(x, 16) for x in data["payload"].split())

        result.mPayLoadLength = len(payload_bytes)

        buf = (ctypes.c_uint8 * result.mPayLoadLength)(*payload_bytes)
        result.mPayLoad = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Extended fields ---
        result.mFrameLength = data["frame_length"]
        result.mBitLength = data["bit_length"]
        result.mFcs = data["fcs"]

        # --- Forwarding fields ---
        result.mForwardingReason = data["forwarding_reason"]
        result.mForwardingFlags = data["forwarding_flags"]

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mPayLoadLength

        return result


class Manager_ETHERNET_ERROR_EX(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_ETHERNET_ERROR_EX
    ID_TEXT = "ETHERNET_ERROR_EX"
    BL_OBJ_CLS = bl_objs.VBLEthernetErrorEx
    CSV_INFO_CLS = CsvLogInfo.EthernetErrorEx

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEthernetErrorEx) -> tuple[CsvLogInfoId, CsvLogInfo.EthernetErrorEx]:
        payload = " ".join(f"{data.mPayLoad[i]:02x}" for i in range(data.mPayLoadLength))

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(data.mHeader.mObjectTimeStamp, data.mHeader.mObjectFlags),
                "channel": data.mChannel,
                "dir": data.mDir,
                "hardware_channel": data.mHardwareChannel,
                "flags": f"{data.mFlags:04x}",
                "error_code": data.mErrorCode,
                "frame_length": data.mFrameLength,
                "bit_length": data.mBitLength,
                "fcs": data.mFcs,
                "payload_length": data.mPayLoadLength,
                "payload": payload,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EthernetErrorEx) -> bl_objs.VBLEthernetErrorEx:
        result: bl_objs.VBLEthernetErrorEx = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mChannel = data["channel"]
        result.mDir = data["dir"]
        result.mHardwareChannel = data["hardware_channel"]

        # --- Flags (hex → uint16) ---
        result.mFlags = int(data["flags"], 16)

        # --- Error info ---
        result.mErrorCode = data["error_code"]
        result.mFrameLength = data["frame_length"]
        result.mBitLength = data["bit_length"]
        result.mFcs = data["fcs"]

        # --- Payload (hex → bytes) ---
        if is_null_or_whitespace(data["payload"]):
            payload_bytes = b""
        else:
            payload_bytes = bytes(int(x, 16) for x in data["payload"].split())

        result.mPayLoadLength = len(payload_bytes)

        buf = (ctypes.c_uint8 * result.mPayLoadLength)(*payload_bytes)
        result.mPayLoad = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mPayLoadLength

        return result


class Manager_EVENT_COMMENT(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_EVENT_COMMENT
    ID_TEXT = "EVENT_COMMENT"
    BL_OBJ_CLS = bl_objs.VBLEventComment
    CSV_INFO_CLS = CsvLogInfo.EventComment

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLEventComment) -> tuple[CsvLogInfoId, CsvLogInfo.EventComment]:
        raw = ctypes.string_at(data.mText, data.mTextLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "commented_event_type": data.mCommentedEventType,
                "text_length": data.mTextLength,
                "text": raw.decode("utf-8"),
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.EventComment) -> bl_objs.VBLEventComment:
        result: bl_objs.VBLEventComment = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Commented event type ---
        result.mCommentedEventType = data["commented_event_type"]

        # --- Text (UTF-8) ---
        text_bytes = data["text"].encode("utf-8")
        result.mTextLength = len(text_bytes)

        buf = (ctypes.c_uint8 * result.mTextLength)(*text_bytes)
        result.mText = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mTextLength

        return result


class Manager_TEST_STRUCTURE(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_TEST_STRUCTURE
    ID_TEXT = "TEST_STRUCTURE"
    BL_OBJ_CLS = bl_objs.VBLTestStructure
    CSV_INFO_CLS = CsvLogInfo.TestStructure

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLTestStructure) -> tuple[CsvLogInfoId, CsvLogInfo.TestStructure]:
        exec_name = ctypes.wstring_at(data.mExecutingObjectName, data.mExecutingObjectNameLength)
        name = ctypes.wstring_at(data.mName, data.mNameLength)
        text = ctypes.wstring_at(data.mText, data.mTextLength)

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "executing_object_identity": data.mExecutingObjectIdentity,
                "test_type": data.mType,
                "unique_no": data.mUniqueNo,
                "action": data.mAction,
                "result": data.mResult,
                "executing_object_name_length": data.mExecutingObjectNameLength,
                "name_length": data.mNameLength,
                "text_length": data.mTextLength,
                "executing_object_name": exec_name,
                "name": name,
                "text": text,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.TestStructure) -> bl_objs.VBLTestStructure:
        result: bl_objs.VBLTestStructure = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mExecutingObjectIdentity = data["executing_object_identity"]
        result.mType = data["test_type"]
        result.mUniqueNo = data["unique_no"]
        result.mAction = data["action"]
        result.mResult = data["result"]

        # --- Executing Object Name ---
        exec_name_bytes = data["executing_object_name"].encode("utf-16le")
        result.mExecutingObjectNameLength = len(exec_name_bytes) // 2
        buf_exec = (ctypes.c_uint16 * result.mExecutingObjectNameLength)(*struct.unpack("<" + "H" * result.mExecutingObjectNameLength, exec_name_bytes))
        result.mExecutingObjectName = ctypes.cast(buf_exec, ctypes.POINTER(ctypes.c_uint16))

        # --- Structure Element Name ---
        name_bytes = data["name"].encode("utf-16le")
        result.mNameLength = len(name_bytes) // 2
        buf_name = (ctypes.c_uint16 * result.mNameLength)(*struct.unpack("<" + "H" * result.mNameLength, name_bytes))
        result.mName = ctypes.cast(buf_name, ctypes.POINTER(ctypes.c_uint16))

        # --- Text ---
        text_bytes = data["text"].encode("utf-16le")
        result.mTextLength = len(text_bytes) // 2
        buf_text = (ctypes.c_uint16 * result.mTextLength)(*struct.unpack("<" + "H" * result.mTextLength, text_bytes))
        result.mText = ctypes.cast(buf_text, ctypes.POINTER(ctypes.c_uint16))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mExecutingObjectNameLength * 2 + result.mNameLength * 2 + result.mTextLength * 2

        return result


class Manager_DATA_LOST_BEGIN(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_DATA_LOST_BEGIN
    ID_TEXT = "DATA_LOST_BEGIN"
    BL_OBJ_CLS = bl_objs.VBLDataLostBegin
    CSV_INFO_CLS = CsvLogInfo.DataLostBegin

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(
        self,
        data: bl_objs.VBLDataLostBegin,
    ) -> tuple[CsvLogInfoId, CsvLogInfo.DataLostBegin]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "channel": data.mChannel,
                "lost_messages": data.mLostMessages,
                "flags": f"{data.mFlags:04x}",
            },
        )

    def convert_csv_to_blf(
        self,
        data: CsvLogInfo.DataLostBegin,
    ) -> bl_objs.VBLDataLostBegin:
        result: bl_objs.VBLDataLostBegin = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        result.mChannel = data["channel"]
        result.mLostMessages = data["lost_messages"]
        result.mFlags = int(data["flags"], 16)

        return result


class Manager_DATA_LOST_END(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_DATA_LOST_END
    ID_TEXT = "DATA_LOST_END"
    BL_OBJ_CLS = bl_objs.VBLDataLostEnd
    CSV_INFO_CLS = CsvLogInfo.DataLostEnd

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(
        self,
        data: bl_objs.VBLDataLostEnd,
    ) -> tuple[CsvLogInfoId, CsvLogInfo.DataLostEnd]:
        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "channel": data.mChannel,
                "lost_messages": data.mLostMessages,
                "flags": f"{data.mFlags:04x}",
            },
        )

    def convert_csv_to_blf(
        self,
        data: CsvLogInfo.DataLostEnd,
    ) -> bl_objs.VBLDataLostEnd:
        result: bl_objs.VBLDataLostEnd = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mChannel = data["channel"]
        result.mLostMessages = data["lost_messages"]
        result.mFlags = int(data["flags"], 16)

        # DataLostEnd は可変長データを持たないため objectSize の追加は不要

        return result


class Manager_DiagRequestInterpretation(Manager):
    BL_OBJ_TYPE = bl_objs.BL_OBJ_TYPE_DIAG_REQUEST_INTERPRETATION
    ID_TEXT = "DIAG_REQUEST_INTERPRETATION"
    BL_OBJ_CLS = bl_objs.VBLDiagRequestInterpretation
    CSV_INFO_CLS = CsvLogInfo.DiagRequestInterpretation

    def get_blf_to_csv_file_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv")}

    def get_csv_to_blf_cvt_info_map(self):
        return {CsvLogInfoId(self.BL_OBJ_TYPE, -1): (self.CSV_INFO_CLS, f"{self.ID_TEXT}.csv", self.convert_csv_to_blf)}

    def convert_blf_to_csv(self, data: bl_objs.VBLDiagRequestInterpretation) -> tuple[CsvLogInfoId, CsvLogInfo.DiagRequestInterpretation]:
        ecu = ctypes.string_at(data.mEcuQualifier, data.mEcuQualifierLength).decode("utf-8")
        variant = ctypes.string_at(data.mVariantQualifier, data.mVariantQualifierLength).decode("utf-8")
        service = ctypes.string_at(data.mServiceQualifier, data.mServiceQualifierLength).decode("utf-8")

        return (
            CsvLogInfoId(self.BL_OBJ_TYPE, -1),
            {
                "timestamp": cvt_timestamp_blf_to_csv(
                    data.mHeader.mObjectTimeStamp,
                    data.mHeader.mObjectFlags,
                ),
                "diag_description_handle": data.mDiagDescriptionHandle,
                "diag_variant_handle": data.mDiagVariantHandle,
                "diag_service_handle": data.mDiagServiceHandle,
                "ecu_qualifier_length": data.mEcuQualifierLength,
                "variant_qualifier_length": data.mVariantQualifierLength,
                "service_qualifier_length": data.mServiceQualifierLength,
                "ecu_qualifier": ecu,
                "variant_qualifier": variant,
                "service_qualifier": service,
            },
        )

    def convert_csv_to_blf(self, data: CsvLogInfo.DiagRequestInterpretation) -> bl_objs.VBLDiagRequestInterpretation:
        result: bl_objs.VBLDiagRequestInterpretation = make_bl_record_obj_with_header(
            self.BL_OBJ_CLS,
            self.BL_OBJ_TYPE,
            data["timestamp"],
        )

        # --- Basic fields ---
        result.mDiagDescriptionHandle = data["diag_description_handle"]
        result.mDiagVariantHandle = data["diag_variant_handle"]
        result.mDiagServiceHandle = data["diag_service_handle"]

        # --- ECU Qualifier ---
        ecu_bytes = data["ecu_qualifier"].encode("utf-8")
        result.mEcuQualifierLength = len(ecu_bytes)
        buf_ecu = (ctypes.c_uint8 * result.mEcuQualifierLength)(*ecu_bytes)
        result.mEcuQualifier = ctypes.cast(buf_ecu, ctypes.POINTER(ctypes.c_uint8))

        # --- Variant Qualifier ---
        variant_bytes = data["variant_qualifier"].encode("utf-8")
        result.mVariantQualifierLength = len(variant_bytes)
        buf_variant = (ctypes.c_uint8 * result.mVariantQualifierLength)(*variant_bytes)
        result.mVariantQualifier = ctypes.cast(buf_variant, ctypes.POINTER(ctypes.c_uint8))

        # --- Service Qualifier ---
        service_bytes = data["service_qualifier"].encode("utf-8")
        result.mServiceQualifierLength = len(service_bytes)
        buf_service = (ctypes.c_uint8 * result.mServiceQualifierLength)(*service_bytes)
        result.mServiceQualifier = ctypes.cast(buf_service, ctypes.POINTER(ctypes.c_uint8))

        # --- Update object size ---
        result.mHeader.mBase.mObjectSize += result.mEcuQualifierLength + result.mVariantQualifierLength + result.mServiceQualifierLength

        return result


class BlfConverter:
    def __init__(self, bl_lib: BinLogLib):
        self.bl_lib = bl_lib
        self.mng_info_dict: dict[int, Manager] = {
            Manager_CAN_MESSAGE.BL_OBJ_TYPE: Manager_CAN_MESSAGE(),
            Manager_CAN_ERROR.BL_OBJ_TYPE: Manager_CAN_ERROR(),
            Manager_CAN_OVERLOAD.BL_OBJ_TYPE: Manager_CAN_OVERLOAD(),
            Manager_CAN_STATISTIC.BL_OBJ_TYPE: Manager_CAN_STATISTIC(),
            Manager_ENV_INTEGER.BL_OBJ_TYPE: Manager_ENV_INTEGER(),
            Manager_ENV_DOUBLE.BL_OBJ_TYPE: Manager_ENV_DOUBLE(),
            Manager_ENV_STRING.BL_OBJ_TYPE: Manager_ENV_STRING(),
            Manager_ENV_DATA.BL_OBJ_TYPE: Manager_ENV_DATA(),
            Manager_CAN_DRIVER_ERROR.BL_OBJ_TYPE: Manager_CAN_DRIVER_ERROR(),
            Manager_CAN_DRIVER_SYNC.BL_OBJ_TYPE: Manager_CAN_DRIVER_SYNC(),
            Manager_APP_TEXT.BL_OBJ_TYPE: Manager_APP_TEXT(),
            Manager_ETHERNET_FRAME.BL_OBJ_TYPE: Manager_ETHERNET_FRAME(),
            Manager_SYS_VARIABLE.BL_OBJ_TYPE: Manager_SYS_VARIABLE(),
            Manager_CAN_ERROR_EXT.BL_OBJ_TYPE: Manager_CAN_ERROR_EXT(),
            Manager_CAN_MESSAGE2.BL_OBJ_TYPE: Manager_CAN_MESSAGE2(),
            Manager_CAN_FD_MESSAGE_64.BL_OBJ_TYPE: Manager_CAN_FD_MESSAGE_64(),
            Manager_CAN_FD_ERROR_64.BL_OBJ_TYPE: Manager_CAN_FD_ERROR_64(),
            Manager_ETHERNET_STATUS.BL_OBJ_TYPE: Manager_ETHERNET_STATUS(),
            Manager_ETHERNET_STATISTIC.BL_OBJ_TYPE: Manager_ETHERNET_STATISTIC(),
            Manager_TRIGGER_CONDITION.BL_OBJ_TYPE: Manager_TRIGGER_CONDITION(),
            Manager_ETHERNET_PHY_STATE.BL_OBJ_TYPE: Manager_ETHERNET_PHY_STATE(),
            Manager_ETHERNET_RX_ERROR.BL_OBJ_TYPE: Manager_ETHERNET_RX_ERROR(),
            Manager_ETHERNET_FRAME_EX.BL_OBJ_TYPE: Manager_ETHERNET_FRAME_EX(),
            Manager_ETHERNET_FRAME_FORWARDED.BL_OBJ_TYPE: Manager_ETHERNET_FRAME_FORWARDED(),
            Manager_ETHERNET_ERROR_EX.BL_OBJ_TYPE: Manager_ETHERNET_ERROR_EX(),
            Manager_EVENT_COMMENT.BL_OBJ_TYPE: Manager_EVENT_COMMENT(),
            Manager_TEST_STRUCTURE.BL_OBJ_TYPE: Manager_TEST_STRUCTURE(),
            Manager_DATA_LOST_BEGIN.BL_OBJ_TYPE: Manager_DATA_LOST_BEGIN(),
            Manager_DATA_LOST_END.BL_OBJ_TYPE: Manager_DATA_LOST_END(),
        }

    @contextmanager
    def blf_handle(self, path: Path, open_type: int):
        """BLF 読み込み専用のコンテキストマネージャ"""
        hFile = self.bl_lib.CreateFileW(str(path), open_type, 0, 0)

        if not hFile:
            raise OSError("BLCreateFileW failed to open BLF")

        try:
            yield hFile
        finally:
            self.bl_lib.CloseHandle(hFile)

    def _detect_header_type(self, hfile) -> int:
        """
        BLF のオブジェクトヘッダ形式を判定する
        戻り値:
            1 = VBLObjectHeader（旧形式）
            2 = VBLObjectHeader2（新形式）
            3 = VBLVarObjectHeader（可変長）
        """
        base = bl_objs.VBLObjectHeaderBase()
        retval = self.bl_lib.PeekObject(hfile, ctypes.pointer(base))
        if retval == 0:
            return 0  # EOF or error

        return base.mHeaderVersion

    def ReadZ(self, log_path: Path, output_dir: Path):
        # hfile = ctypes.c_void_p(self.bl_lib.CreateFileW(str(log_path), GENERIC_READ))

        # if hfile == NULLPTR:
        #     return

        with self.blf_handle(log_path, GENERIC_READ) as hfile:
            fstat = bl_objs.VBLFileStatisticsEx()
            fstat.mStatisticsSize = ctypes.sizeof(bl_objs.VBLFileStatisticsEx)
            retval = self.bl_lib.GetFileStatisticsEx(hfile, ctypes.pointer(fstat))
            if retval == BL_FUNC_RESULT_FAIL:
                print("[ERROR] GetFileStatisticsEx is FAILED")
                return

            file_stat_info: log_info.FileStatisticInfo = {}
            file_stat_info["app_id"] = fstat.mApplicationID
            file_stat_info["version"] = f"{fstat.mApplicationMajor}.{fstat.mApplicationMinor:0>2}.{fstat.mApplicationBuild:0>2}"
            mst = fstat.mMeasurementStartTime

            dt = datetime.datetime(
                mst.wYear,
                mst.wMonth,
                mst.wDay,
                mst.wHour,
                mst.wMinute,
                mst.wSecond,
                mst.wMilliseconds * 1000,
            )
            file_stat_info["start_time"] = dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

            print(file_stat_info)

            with open(output_dir / "FILE_STATISTICS.csv", "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=list(CsvLogInfo.FileStatistic.__annotations__.keys()),
                )
                writer.writeheader()
                writer.writerow(file_stat_info)

            print(f"filestatistics.mObjectCount: {fstat.mObjectCount} / filestatistics.mObjectsRead: {fstat.mObjectsRead}")

            print("=========")

            mng_info_map = {}
            for item in self.mng_info_dict.values():
                mng_info_map.update(item.get_blf_to_csv_cvt_info_map())

            csv_info_config_map = {}
            for item in self.mng_info_dict.values():
                csv_info_config_map.update(item.get_blf_to_csv_file_info_map())

            count = 0
            objheader = ctypes.pointer(bl_objs.VBLObjectHeaderBase())
            peek_result = 1
            with MultiCsvWriter(csv_info_config_map, output_dir, flush_threshold=100) as w:
                while peek_result != 0:
                    count = count + 1
                    peek_result = self.bl_lib.PeekObject(hfile, objheader)
                    if peek_result == 1:
                        if objheader.contents.mObjectType in mng_info_map:
                            # manager = self.mng_info_dict[objheader.contents.mObjectType]
                            blf_data_type, csv_data_type, converter = mng_info_map[objheader.contents.mObjectType]
                            data = blf_data_type()
                            data.mHeader.mBase = objheader.contents
                            read_result = self.bl_lib.ReadObjectsecure(
                                hfile,
                                ctypes.pointer(data.mHeader.mBase),
                                ctypes.sizeof(data),
                            )

                            if read_result != 0:
                                # d = cvt_func(data)

                                id, info = converter(data)
                                print(f"id: {id} / mBase.mHeaderVersion: {data.mHeader.mBase.mHeaderVersion} / mHeader.mObjectFlags: {data.mHeader.mObjectFlags} / {info}")
                                if id in csv_info_config_map:
                                    w.lazy_writerow(id, info)
                            else:
                                print("ERROR")

                            # self.bl_lib.FreeObject(hfile, ctypes.byref(data.mHeader.mBase))
                        else:
                            print(f"SKIP {objheader.contents.mObjectType}")
                            peek_result = self.bl_lib.SkipObject(hfile, objheader)

        return

    def WriteZ(self, log_path: Path, target_dir: Path):
        mng_info_map = {}
        for item in self.mng_info_dict.values():
            mng_info_map.update(item.get_blf_to_csv_cvt_info_map())

        csv_to_blf_cvt_info_map = {}
        convert_map = {}
        for item in self.mng_info_dict.values():
            for k, v in item.get_csv_to_blf_cvt_info_map().items():
                target_path = target_dir / Path(v[1])
                if target_path.exists():
                    csv_to_blf_cvt_info_map.update({k: (v[0], target_path)})
                convert_map.update({k: v[2]})

        with open(target_dir / "FILE_STATISTICS.csv", "r", newline="", encoding="utf-8") as f:
            # reader = csv.DictReader(f)
            reader = CsvTypedDictReader(f, CsvLogInfo.FileStatistic)
            fstat_list: list[CsvLogInfo.FileStatistic] = [item for item in reader]
            print(fstat_list)

        fstat = fstat_list[0]
        (major, minor, build) = (int(item) for item in fstat["version"].split("."))

        m = re.match(pattern, fstat["start_time"])
        d = {k: int(v) for k, v in m.groupdict().items()}

        st = bl_objs.SYSTEMTIME()
        st.wYear = d["year"]
        st.wMonth = d["month"]
        st.wDay = d["day"]
        st.wDayOfWeek = datetime.date(d["year"], d["month"], d["day"]).weekday()
        st.wHour = d["hour"]
        st.wMinute = d["minute"]
        st.wSecond = d["second"]
        st.wMilliseconds = d["msec"]
        print(f"Set Meassurement Start {st.wDay}.{st.wMonth}.{st.wYear} {st.wHour}:{st.wMinute}:{st.wSecond}")
        with self.blf_handle(log_path, GENERIC_WRITE) as hfile:
            retval = self.bl_lib.SetApplication(hfile, bl_objs.BL_APPID_CANOE, major, minor, build)
            print(retval)
            retval = self.bl_lib.SetMeasurementStartTime(hfile, ctypes.pointer(st))
            print(retval)
            # set write options (compression level)
            # retval = self.bl_lib.SetWriteOptions(hfile, 6, 0)
            retval = self.bl_lib.SetWriteOptions(hfile, 10, 0)

            # print(convert_map)
            with MultiCsvReader(csv_to_blf_cvt_info_map, timestamp_key="timestamp") as reader:
                for id, row in reader:
                    obj = convert_map[id](row)
                    # obj = convert_map[id](row)
                    retval = self.bl_lib.WriteObject(hfile, ctypes.pointer(obj.mHeader.mBase))

        return


if __name__ == "__main__":
    lib_file = "binlog.dll"
    lib_path = Path(lib_file).absolute()
    binlog = ctypes.cdll.LoadLibrary(str(lib_path))
    bl_lib = BinLogLib(binlog=binlog)
    cvt = BlfConverter(bl_lib)

    # blf_file = "data/test.blf"
    # blf_file = "data/CANoe_Logfile.blf"
    # blf_file = "data/Python_Logging.blf"
    # blf_file = "data/Ethernet.blf"
    # blf_file = "data/TractorECU_CANOE.blf"
    # blf_file = "data/CANBasicASR_Logging.blf"
    # blf_file = "data/DotNet.blf"
    # blf_file = "data/Log_001.blf"
    # blf_file = "data/Python_Logging.blf"
    # blf_file = "data/A825System_CANOE.blf"
    # blf_file = "data/A429BasicFDX_A429MainDemoOffline.blf"
    # blf_file = "data/Truck.blf"
    # blf_file = "data/Debug.blf"
    # blf_file = "data/Easy.blf"
    # blf_file = "data/Stress.blf"

    base_dir = Path(r"C:\work\canoe-logger\data")
    for id in ["test_CAN_MESSAGE2"]:
        target_dir = base_dir / id
        init_csv_dir = target_dir / "init_csv"
        blf_dir = target_dir / "blf"
        result_csv_dir = target_dir / "result_csv"
        print(f"init_csv: {init_csv_dir} | blf_dir: {blf_dir} | result_csv_dir: {result_csv_dir}")
        # test用CSV⇒BLF
        blf_path = Path(blf_dir / f"{id}.blf").absolute()
        cvt.WriteZ(blf_path, init_csv_dir)
        # BLF⇒確認用CSV
        cvt.ReadZ(blf_path, result_csv_dir)
    # # for id in ["test"]:
    # for id in ["Ethernet"]:
    #     blf_file = f"data/{id}.blf"

    #     blf_path = Path(blf_file).absolute()

    #     if not Path(blf_path).exists():
    #         print("not found")
    #         sys.exit()

    #     output_dir = Path(f"./data/{id}")
    #     output_dir.mkdir(parents=True, exist_ok=True)
    #     # with open(
    #     #     output_dir / "CAN_MESSAGE.csv", "r", newline="", encoding="utf-8"
    #     # ) as f:
    #     #     # reader = TypedDictReader(f, log_info.VBLCANMessageInfo)
    #     #     reader = csv.DictReader(f)
    #     #     for row in reader:
    #     #         print(row)

    #     # sys.exit()
    #     cvt.ReadZ(blf_path, output_dir)
    #     # cvt.WriteZ(blf_path, output_dir)
