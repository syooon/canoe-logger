from enum import IntEnum
from typing import NamedTuple, TypedDict


class CanoeLogEventKind(IntEnum):
    UNKNONW_EVENT = 0
    CAN_MSG_EVENT_ON_CAN_FD_CH = 1
    CAN_ERR_FRAME_EVENT_ON_CAN_FD_CH = 2
    CAN_BUS_STAT_EVENT = 3
    SYS_VAR_EVENT = 4


class CanMsgEventOnCanFdChDict(TypedDict):
    time: str
    channel: str
    dir: str
    can_id: str
    msg_label: str
    brs: str
    esi: str
    dlc: str
    data_length: str
    signals: str
    msg_duration: str
    msg_length: str
    flags: str
    crc: str
    bit_timing_conf_arb: str
    bit_timing_conf_data: str
    bit_timing_conf_ext_arb: str
    bit_timing_conf_ext_data: str


class CanMsgEventOnCanFdChCompactDict(TypedDict):
    time: str
    channel: str
    dir: str
    can_id: str
    msg_label: str
    brs: str
    esi: str
    dlc: str
    data_length: str
    signals: str


class CanErrFrameMsgEventOnCanFdChDict(TypedDict):
    time: str
    channel: str
    dir: str
    error_text: str
    flags: str
    code: str
    code_ext: str
    phase: str
    position: str
    can_id: str
    brs: str
    esi: str
    dlc: str
    data_length: str
    signals: str
    msg_duration: str
    ext_flags: str
    crc: str
    bit_timing_conf_arb: str
    bit_timing_conf_data: str
    bit_timing_conf_ext_arb: str
    bit_timing_conf_ext_data: str


class CanBusStatEventDict(TypedDict):
    time: str
    channel: str
    data_frame_cnt: str
    remote_frame_cnt: str
    ext_data_frame_cnt: str
    ext_remote_frame_cnt: str
    error_frame_cnt: str
    overload_frame_cnt: str
    busload_percent: str


class SysVarEventDict(TypedDict):
    time: str
    svtype: str
    symbolic: str
    signed: str
    path: str
    valuetype: str
    count: str
    value: str


class UnknownEventDict(TypedDict):
    line_content: str


ParsedInfoDictType = (
    CanMsgEventOnCanFdChDict
    | CanMsgEventOnCanFdChCompactDict
    | CanErrFrameMsgEventOnCanFdChDict
    | CanBusStatEventDict
    | SysVarEventDict
    | UnknownEventDict
)


class ParseResult(NamedTuple):
    is_ok: bool
    parsed_info: ParsedInfoDictType
