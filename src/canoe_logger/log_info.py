from decimal import Decimal
from typing import TypedDict


class CsvLogInfo:
    class FileStatistic(TypedDict):
        app_id: int
        version: str
        start_time: str

    # class CANMessage(TypedDict):
    #     timestamp: Decimal
    #     channel: int
    #     dir: int
    #     id: str
    #     ide: int
    #     dlc: int
    #     data: str
    #     flags: str
    #     rtr: int

    class CANMessage(TypedDict):
        timestamp: Decimal
        channel: int
        dir: int
        id: str
        ide: int
        dlc: int
        data: str
        rtr: int
        wu: int
        nerr: int

    class CANMessage2(TypedDict):
        timestamp: Decimal
        channel: int
        dir: int
        id: str
        ide: int
        dlc: int
        data: str
        rtr: int
        wu: int
        nerr: int
        frame_length: int
        bit_count: int

    class EthernetStatistic(TypedDict):
        timestamp: Decimal
        channel: int
        rcv_ok_hw: int
        xmit_ok_hw: int
        rcv_error_hw: int
        xmit_error_hw: int
        rcv_bytes_hw: int
        xmit_bytes_hw: int
        rcv_no_buffer_hw: int
        sqi: int
        hardware_channel: int

    class EthernetStatus(TypedDict):
        timestamp: Decimal
        channel: int
        is_valid_phy_state: int
        is_valid_phy_event: int
        is_valid_hadware_channel: int
        phy_state: int
        phy_event: int
        hadware_channel: int

    class EthernetPhyState(TypedDict):
        timestamp: Decimal
        channel: int
        flags: str
        link_status: int
        ethernet_phy: int
        duplex: int
        mdi: int
        connector: int
        clockMode: int
        pairs: int
        hardware_channel: int
        bitrate: int
        link_up_duration: int

    class EthernetFrame(TypedDict):
        timestamp: Decimal
        channel: int
        source_address: str
        destination_address: str
        dir: int
        eth_type: str
        tpid: int
        tci: int
        payload_length: int
        payload: str

    class EthernetFrameEx(TypedDict):
        timestamp: Decimal
        struct_length: str
        flags: str
        channel: str
        hardware_channel: str
        frame_duration: str
        frame_checksum: str
        dir: str
        frame_length: str
        frame_handle: str
        frame_data: str

    class EthernetRxError(TypedDict):
        timestamp: Decimal
        channel: int
        flags: str
        error_code: int
        frame_length: int
        hardware_channel: int
        payload_length: int
        payload: str

    class EthernetFrameForwarded(TypedDict):
        timestamp: Decimal
        channel: int
        dir: int
        hardware_channel: int
        source_address: str
        destination_address: str
        eth_type: str
        tpid: int
        tci: int
        payload_length: int
        payload: str
        frame_length: int
        bit_length: int
        fcs: int
        forwarding_reason: int
        forwarding_flags: int

    class EthernetErrorEx(TypedDict):
        timestamp: Decimal
        channel: int
        dir: int
        hardware_channel: int
        flags: str
        error_code: int
        frame_length: int
        bit_length: int
        fcs: int
        payload_length: int
        payload: str

    class EventComment(TypedDict):
        timestamp: Decimal
        commented_event_type: int
        text_length: int
        text: str

    class CANErrorFrame(TypedDict):
        timestamp: Decimal
        channel: str
        length: str

    class CANErrorFrameExt(TypedDict):
        timestamp: Decimal
        channel: int
        length: int
        # --- mFlags ---
        sja1000_ecc_valid: int
        vector_core_error_code_valid: int
        vector_core_error_position_valid: int
        vector_core_frame_length_valid: int
        # --- mECC ---
        ecc_error_code: int
        ecc_error_type: int
        # --- mFlagsExt ---
        segment: int
        direction_rx: int
        error_code: int
        extended_direction: int
        application_tx: int
        position: int
        dlc: int
        id: int
        ide: int
        frame_length_in_ns: int
        data: str

    class CANFDMessage64(TypedDict):
        timestamp: Decimal
        channel: int
        dir: int  # 0=Rx, 1=Tx, 2=TxRq

        # CAN ID
        id: int
        ide: int

        # FD flags
        fdf: int
        brs: int
        esi: int
        srr: int
        r0: int
        r1: int

        # Classic CAN flags
        rtr: int
        wu: int
        nerr: int
        tx_ack: int
        tx_req: int
        is_burst_frame: int
        single_shot_mode: int
        single_shot_reason: int

        # DLC / Data
        dlc: int
        valid_data_bytes: int
        data: str  # CSV 出力のため hex string に変更

        # Frame timing
        frame_length: int
        bit_count: int
        time_offset_brs_ns: int
        time_offset_crc_del_ns: int

        # CRC
        crc_val: int
        crc_stuff_count_field: int
        crc_stuff_count_parity: int
        crc_iso_format: int

        # Tx counters
        tx_count: int

        # Arbitration phase bit timing
        btr_cfg_arb_quartz_freq_mhz: int
        btr_cfg_arb_prescaler: int
        btr_cfg_arb_tq_per_bit: int
        btr_cfg_arb_sampling_point_percent: int

        # Data phase bit timing
        btr_cfg_data_quartz_freq_mhz: int
        btr_cfg_data_prescaler: int
        btr_cfg_data_tq_per_bit: int
        btr_cfg_data_sampling_point_percent: int

        # Extended bit timing
        ext_data_offset: int
        btr_ext_arb_tseg1: int
        btr_ext_arb_tseg2: int
        btr_ext_arb_prescaler: int
        btr_ext_arb_quartz_freq_enum: int
        btr_ext_data_tseg1: int
        btr_ext_data_tseg2: int
        btr_ext_data_prescaler: int
        btr_ext_data_quartz_freq_enum: int

    class CANFDErrorFrame64(TypedDict):
        # Timestamp
        timestamp: Decimal

        # Basic CAN FD error frame fields
        channel: int
        dlc: int
        valid_data_bytes: int

        # ECC (8bit)
        ecc_error_code: int
        ecc_error_type: int

        # mFlags (16bit)
        sja1000_ecc_valid: int
        vector_core_error_code_valid: int
        vector_core_error_position_valid: int
        vector_core_frame_length_valid: int

        # mErrorCodeExt (16bit)
        error_code_ext_segment: int
        error_code_ext_direction_rx: int
        error_code_ext_error_code: int
        error_code_ext_extended_direction: int
        error_code_ext_application_tx: int

        # mExtFlags (16bit) — CAN FD specific flags
        ext_fdf: int
        ext_brs: int
        ext_esi: int
        ext_error_phase: int
        ext_fd_channel: int

        # Extended bit timing offset
        ext_data_offset: int

        # CAN ID
        id: int
        ide: int

        # Frame timing
        frame_length: int
        time_offset_brs_ns: int
        time_offset_crc_del_ns: int

        # CRC (32bit)
        crc_val: int
        crc_stuff_count_field: int
        crc_stuff_count_parity: int
        crc_iso_format: int

        # Error position
        error_position: int

        # Data (hex string)
        data: str

        # Arbitration phase bit timing
        btr_cfg_arb_quartz_freq_mhz: int
        btr_cfg_arb_prescaler: int
        btr_cfg_arb_tq_per_bit: int
        btr_cfg_arb_sampling_point_percent: int

        # Data phase bit timing
        btr_cfg_data_quartz_freq_mhz: int
        btr_cfg_data_prescaler: int
        btr_cfg_data_tq_per_bit: int
        btr_cfg_data_sampling_point_percent: int

        # Extended bit timing (ISO)
        btr_ext_arb_tseg1: int
        btr_ext_arb_tseg2: int
        btr_ext_arb_prescaler: int
        btr_ext_arb_quartz_freq_enum: int

        btr_ext_data_tseg1: int
        btr_ext_data_tseg2: int
        btr_ext_data_prescaler: int
        btr_ext_data_quartz_freq_enum: int

    class CANDriverStatistic(TypedDict):
        timestamp: Decimal
        channel: str
        bus_load: str
        standard_data_frames: str
        extended_data_frames: str
        standard_remote_frames: str
        extended_remote_frames: str
        error_frames: str
        overload_frames: str

    class CANOverloadFrame(TypedDict):
        timestamp: Decimal
        channel: str

    class EnvironmentVariable(TypedDict):
        timestamp: Decimal
        name: str
        data_length: str
        data: str

    class TriggerCondition(TypedDict):
        timestamp: Decimal
        state: int
        trigger_block_name_length: int
        trigger_condition_length: int
        trigger_block_name: str
        trigger_condition: str

    class CANDriverError(TypedDict):
        timestamp: Decimal
        channel: int
        tx_errors: int
        rx_errors: int
        error_code: int

    class CANDriverHwSync(TypedDict):
        timestamp: Decimal
        channel: int
        hwsync_flags_tx: int
        hwsync_flags_rx: int
        hwsync_flags_rx_this: int

    class AppText(TypedDict):
        timestamp: Decimal
        source: str
        text_length: int
        text: str

    class SystemVariable(TypedDict):
        timestamp: Decimal
        sys_var_type: str
        represention: str
        name_length: str
        data_length: str
        name: str
        data: str

    class TestStructure(TypedDict):
        timestamp: Decimal
        executing_object_identity: int
        test_type: int
        unique_no: int
        action: int
        result: int
        executing_object_name_length: int
        name_length: int
        text_length: int
        executing_object_name: str
        name: str
        text: str

    class DataLostBegin(TypedDict):
        timestamp: Decimal
        channel: int
        lost_messages: int
        flags: str

    class DataLostEnd(TypedDict):
        timestamp: Decimal
        channel: int
        lost_messages: int
        flags: str

    class DiagRequestInterpretation(TypedDict):
        timestamp: Decimal
        diag_description_handle: int
        diag_variant_handle: int
        diag_service_handle: int
        ecu_qualifier_length: int
        variant_qualifier_length: int
        service_qualifier_length: int
        ecu_qualifier: str
        variant_qualifier: str
        service_qualifier: str


# class FileStatisticInfo(TypedDict):
#     app_id: int
#     version: str
#     start_time: str


# class VBLCANMessageInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     dir: int
#     id: str
#     ide: int
#     dlc: int
#     data: str
#     flags: str
#     rtr: int


# class VBLCANMessage2Info(TypedDict):
#     timestamp: Decimal
#     channel: int
#     dir: int
#     id: str
#     ide: int
#     dlc: int
#     data: str
#     flags: str
#     rtr: int
#     frame_length: int
#     bit_count: int


# class VBLEthernetStatisticInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     rcv_ok_hw: int
#     xmit_ok_hw: int
#     rcv_error_hw: int
#     xmit_error_hw: int
#     rcv_bytes_hw: int
#     xmit_bytes_hw: int
#     rcv_no_buffer_hw: int
#     sqi: int
#     hardware_channel: int


# class VBLEthernetStatusInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     flags: str
#     link_status: int
#     ethernet_phy: int
#     duplex: int
#     mdi: int
#     connector: int
#     clockMode: int
#     pairs: int
#     hardware_channel: int
#     bitrate: int
#     link_up_duration: int


# class VBLEthernetFrameInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     source_address: str
#     destination_address: str
#     dir: int
#     eth_type: str
#     tpid: int
#     tci: int
#     payload_length: int
#     payload: str


# class VBLEthernetFrameExInfo(TypedDict):
#     timestamp: Decimal
#     struct_length: str
#     flags: str
#     channel: str
#     hardware_channel: str
#     frame_duration: str
#     frame_checksum: str
#     dir: str
#     frame_length: str
#     frame_handle: str
#     frame_data: str


# class VBLCANErrorFrameInfo(TypedDict):
#     timestamp: Decimal
#     channel: str
#     length: str


# class VBLCANErrorFrameExtInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     flags: str
#     flags_ext: str
#     ecc: str
#     length: int
#     position: int
#     id: str
#     ide: int
#     dlc: int
#     data: str
#     frame_length_in_ns: int


# # class VBLCANMessage2Info(TypedDict):
# #     timestamp: Decimal
# #     channel: int
# #     dir: int
# #     id: str
# #     ide: int
# #     fdf: int
# #     dlc: int
# #     data: str
# #     flags: str
# #     rtr: int
# #     frame_length: int
# #     bit_count: int


# class VBLCANFDFrame64Info(TypedDict):
#     timestamp: Decimal
#     channel: int
#     dir: int
#     id: str
#     ide: int
#     fdf: int
#     dlc: int
#     valid_data_bytes: int
#     data: str
#     flags: str
#     rtr: int
#     frame_length: int
#     bit_count: int
#     crc: str
#     tx_count: int
#     btr_cfg_arb: str
#     btr_cfg_data: str
#     time_offset_brs_ns: int
#     time_offset_crc_del_ns: int
#     ext_data_offset: int
#     btr_ext_arb: str
#     btr_ext_data: str


# class VBLCANFDErrorFrame64Info(TypedDict):
#     timestamp: Decimal
#     channel: str
#     dlc: str
#     valid_data_bytes: str
#     ecc: str
#     flags: str
#     error_code_ext: str
#     ext_flags: str
#     ext_data_offset: str
#     id: str
#     frame_length: str
#     btr_cfg_arb: str
#     btr_cfg_data: str
#     time_offset_brs_ns: str
#     time_offset_crc_del_ns: str
#     crc: str
#     errorPosition: str
#     data: str
#     bit_timing_conf_arb: str
#     bit_timing_conf_data: str
#     bit_timing_conf_ext_arb: str
#     bit_timing_conf_ext_data: str


# class VBLCANDriverStatisticInfo(TypedDict):
#     timestamp: Decimal
#     channel: str
#     bus_load: str
#     standard_data_frames: str
#     extended_data_frames: str
#     standard_remote_frames: str
#     extended_remote_frames: str
#     error_frames: str
#     overload_frames: str


# class VBLCANOverloadFrameInfo(TypedDict):
#     timestamp: Decimal
#     channel: str


# class VBLEnvironmentVariableInfo(TypedDict):
#     timestamp: Decimal
#     name: str
#     data_length: str
#     data: str


# class VBLTriggerConditionInfo(TypedDict):
#     timestamp: Decimal
#     state: int
#     trigger_block_name_length: int
#     trigger_condition_length: int
#     trigger_block_name: str
#     trigger_condition: str


# class VBLCANDriverErrorInfo(TypedDict):
#     timestamp: Decimal
#     channel: int
#     tx_errors: int
#     rx_errors: int
#     error_code: int


# class VBLAppTextInfo(TypedDict):
#     timestamp: Decimal
#     source: str
#     text_length: int
#     text: str


# class SystemVariableInfo(TypedDict):
#     timestamp: Decimal
#     sys_var_type: str
#     represention: str
#     name_length: str
#     data_length: str
#     name: str
#     data: str


# __all__ = [
#     "VBLCANMessageInfo",
# ]
