# 2026-11-03 语音交互进展

今天把实体按钮、摄像头选中的小节、语音问答和 Max 播放串起来做了多轮实机试用。终端日志确认语音程序收到了 Teensy 发出的 RECORD、PLAY 和 STOP 事件，读取了摄像头选中的小节，并向 Max 发送了对应的 OSC。迭代重点是让用户可以自然表达，同时减少因为转写含糊或模型误解而播错声部的情况。

## 新增交互

- **问位置和可选声部。** 系统可朗读当前选中的小节、前一小节或后一小节，也可以从项目的声部清单朗读可选的乐谱声部。位置取自开始录音时的选择。
- **问声部在某小节有没有演奏。** 系统用 MusicXML 的音符和休止信息回答，例如 “Does flute one have notes in this measure?”。明确问到单个声部后，可以继续说 “Can I hear it?” 或 “Could you play that one for me?”，从刚才问到的小节播放该声部。
- **播放前提示起始小节休止的声部。** 播放多个声部时，只播报起始小节里休止的那些声部，然后按请求的范围播放。例如第 13 小节的 Horn 3 休止，但它在第 15 小节进入，所以第 13–16 小节的播放请求仍包含 Horn 3。
- **重播上一次播放。** “Go back to my last command” 和 “Play the last command again” 会使用本次运行中最后一条成功发送的播放指令，包括声部和小节范围。即使手指移到其他小节，重播仍使用原范围。

## 实机日志推动的修正

| 日志中的情况 | 当前处理 |
| --- | --- |
| “Play violin from the curve measure” 被解析成 Violin 1 | 裸说有多个编号的声部时先询问。选定 Violin 2 后，按录音时冻结的小节播放。多声部请求会保留其他已点名的声部和原来的范围。 |
| “Play flute four and horn four” 同时误报两个声部不存在 | 只报 Flute 4 不可用。用户确认后可以播放 Horn 4。 |
| Timpani 和 Violin 3 被替换成 Bass Drum 和 Violin 2 | 核对明确点名的声部。遇到不可用声部时先播报并等待确认，确认后只发送剩余的声部。播放确认日志根据实际发送的 OSC 生成。 |
| “Then play it” 被转写成 “They play it” 或 “Sam play it” | 有明确的上一个查询声部时，转写开头含糊会触发声部和范围的语音确认。“Oh yes” 和 “Yeah, go ahead” 等确认方式可以继续执行。测试覆盖了曾经误触发播放的否定句和闲聊转写。 |
| “Is timpunny playing in this measure?” 和单独说 “Timpani” 得到了不准确或不相关的回答 | 无法辨认名称时说明没听清。明确识别到 Timpani 时说明这份乐谱没有定音鼓声部。军鼓和长笛的部分变形问句可以直接查谱。 |
| 指向第 14 小节时，问前一小节却回答 14 | 现在回答 13。请求从前一小节播到下一小节且没有点名声部时，系统按 Full Mix 播放第 13–15 小节。 |
| “Play the full mix” 沿用了上次的第 12 小节 | 普通 Full Mix 语音请求从当前选中的小节开始，指向 14 时发送第 14–16 小节。像 “On plays of full mix” 这样的含糊转写先读回范围，确认后播放。 |

## 验证和下一轮实机测试

143 项自动测试通过，其中 44 项覆盖语音问答和交互，61 项覆盖规则解析，22 项覆盖控制器，16 项覆盖 OSC 命令。针对日志中的原句，测试检查了回复内容、是否等待确认，以及最终发出的 OSC 声部和范围。测试以转写文本驱动控制器，实际用户的语音识别率仍待测量。

实机日志还记录了两种不同的运行现象。macOS 的 Input Monitoring 提示涉及键盘监听，日志里的 Teensy 按钮事件仍有收到。另一次 RECORD 在系统处理上一轮时被忽略，后续应在实机测试中记录这一情况，特别是用户在语音回复期间尝试开始下一轮时。

下一轮用不同用户在实际麦克风和按钮上完成相同任务，由用户自行组织说法。记录第一次是否完成、是否需要确认或重说、最终声部和范围是否正确，以及从松开 RECORD 到反馈的时间。对照转写文本和最终 OSC，可以区分识别错误、意图解析错误和播放错误。

### 本机启动

摄像头程序在单独的终端运行。在项目目录启动语音程序。以下串口和麦克风编号来自本次测试设备。

```bash
.venv/bin/python -B camera/voice_mvp.py --serial /dev/cu.usbmodem154611801 --device 5
```

实现和验证入口见 [voice_mvp.py](../../camera/voice_mvp.py)、[voice_parser.py](../../camera/voice_parser.py)、[voice_queries.py](../../camera/voice_queries.py) 和 [test_voice_queries.py](../../camera/test_voice_queries.py)。基础问答和休止提示见 [Voice Queries and Rest Feedback](Voice-Queries-and-Rest-Feedback.md)。
