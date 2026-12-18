# T01 离线识别运行环境与许可索引

Windows x64 版本：使用本机 TideWatch 中的 CPython 3.12.14、识别必要依赖和原版 YOLOX-S 权重，不含其服务、网页、样例图片、视频或用户数据。本目录下的 [detector-source.md](detector-source.md) 记录了权重、来源及校验值；[detector-apache-2.0.txt](detector-apache-2.0.txt) 是上游项目许可全文。复用的检测代码只针对 COCO person 类，本版默认整图检测，关闭 ONNX Runtime 遥测。

运行时通过 `runtime/python312._pth` 仅加载随附目录和项目根目录。建议使用 `runtime/python.exe -I -B -X utf8 start.py --no-browser`。不需要安装 Python 或 pip；重建环境所需 Python 包版本见 [requirements.txt](../requirements.txt)。

随包许可文件如下；除 CPython 外，下表相对路径都以 `runtime/Lib/site-packages/` 为起点。

| 组件 | 许可及声明 |
| --- | --- |
| CPython 3.12.14 | [runtime/LICENSE.txt](../runtime/LICENSE.txt) |
| NumPy 2.3.5 | `numpy-2.3.5.dist-info/LICENSE.txt`（含打包依赖说明） |
| OpenCV Headless 5.1.0.95 | `cv2/LICENSE.txt`、`cv2/LICENSE-3RD-PARTY.txt` |
| ONNX Runtime 1.32.0 | `onnxruntime/LICENSE`、`onnxruntime/ThirdPartyNotices.txt`、`onnxruntime/Privacy.md` |
| Pillow 13.0.0 | `pillow-13.0.0.dist-info/licenses/LICENSE` |
| FlatBuffers 26.12.11 | `flatbuffers-26.12.11.dist-info/licenses/LICENSE` |
| packaging 26.4 | `packaging-26.4.dist-info/licenses/` 中的 LICENSE、LICENSE.APACHE、LICENSE.BSD |
| Protobuf 7.37.0 | `protobuf-7.37.0.dist-info/LICENSE` |
