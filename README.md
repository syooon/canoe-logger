## レコード情報
### CAN_MESSAGE
#### 概要
CAN チャンネル上で受信または送信された CAN データ、または CAN リモートフレーム<br>
※CANoe/CANalyzer バージョン 7.2 まで使用されていた旧式オブジェクト

#### 対応オブジェクト
BL_OBJ_TYPE_CAN_MESSAGE

| 項目名 | データ型 | 説明 |
|-|-|-|
| timestamp | Decimal | タイムスタンプ(単位：秒) |
| channel | int | 通信チャネル  |
| dir | int | [フレーム通信方向情報](#dir) |
| id | str | CAN-ID (16進数表記) | 
| ide | int | [IDE](#ide) |
| dlc | int | [DLC](#dlc) |
| data | str | データフィールドの各バイトデータ (16進数表記) を空白 (" ") により結合した情報 |
| rtr | int | [RTR](#rtr) |
| wu | int | [Wake Up Message (high voltage)](#wu) |
| frame_length | int | [Frame Length](#frame_length) |
| bit_count | int | [Bit Count](#bit_count) |

### CAN_MESSAGE2
#### 概要
CAN チャンネル上で受信または送信された CAN データ、または CAN リモートフレーム<br>
※CANoe/CANalyzer バージョン 7.5 から使用されている新式オブジェクト

#### 対応オブジェクト
BL_OBJ_TYPE_CAN_MESSAGE2

| 項目名 | データ型 | 説明 |
|-|-|-|
| timestamp | Decimal | タイムスタンプ(単位：秒) |
| channel | int | 通信チャネル  |
| dir | int | [フレーム通信方向情報](#dir) |
| id | str | CAN-ID (16進数表記) | 
| ide | int | [IDE](#ide) |
| dlc | int | [DLC](#dlc) |
| data | str | データフィールドの各バイトデータ (16進数表記) を空白 (" ") により結合した情報 |
| rtr | int | [RTR](#rtr) |
| wu | int | [Wake Up Message (high voltage)](#wu) |
| nerr | int | [Single wire operation](#nerr) |


## 1.1. 共通情報
### フレーム通信方向情報<a id="dir"></a>
CANoe/CANalyzer基点のフレームの通信に関する情報。
| 値 | 意味 |
|-|-|
| 0 | Rx (受信) |
| 1 | Tx (送信)<br>フレームが実際に送信された状態 |
| 2| TxRq (送信要求)<br>送信要求あるが、送信されていない状態 |

### IDE (IDentifier Extention bit)<a id="ide"></a>
標準フレーム、拡張フレームを識別するための情報。
| 値 | 意味 |
|-|-|
| 0 | 標準フレーム |
| 1 | 拡張フレーム |

### DLC (Data Length Code)<a id="dlc"></a>
フレーム内のデータフィールドのバイト数を受信側に知らせる情報。<br>
4bit長情報(0-15)。<br>
Classical CAN、CAN FDで意味が異なる。
| DLC | CAN | CAN FD |
| - | - | -  |
| 0-8 | 0-8 | 0-8 |
|  9  | 8 | 12 |
| 10  | 8 | 16 |
| 11  | 8 | 20 |
| 12  | 8 | 24 |
| 13  | 8 | 32 |
| 14  | 8 | 48 |
| 15  | 8 | 64 |

### RTR（Remote Transmission Request）<a id="rtr"></a>
リモートフレームかデータフレームかを示す1ビットの識別子
| 値 | 意味 |
|-|-|
| 0 | データフレーム |
| 1 | リモートフレーム |

### Wake Up Message (high voltage)<a id="wu"></a>
高電圧で送信された Wake-up 用の CAN フレームかを示す1ビットの識別子。<br>
スリープ中の ECU を起こすための専用信号。<br>
ISO11898-5 の電気仕様に基づく。
| 値 | 意味 |
|-|-|
| 0 | No WU |
| 1 | WU |

###  Single wire operation <a id="nerr"></a>
Single-Wire CAN（低速 CAN）のライン異常を示す1ビットの識別子。<br>
| 値 | 意味 |
|-|-|
| 0 | No WU |
| 1 | WU |

###  Frame Length <a id="frame_length"></a>


###  Bit Count <a id="bit_count"></a>