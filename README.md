# Polygraph Exam Software

Desktop polygraph examination software using **GSR (galvanic skin response)** from the [ZYTO Hand Cradle](https://github.com/SEAS2025/zyto-hand-cradle-monitor) over USB serial.

## Features

- **Live GSR chart** from Hand Cradle finger contacts (1 & 5)
- **Structured exam workflow**: baseline → pre-question → question → response window
- **Question templates**: Quick Screen, Standard CQT, Guilty Knowledge Test
- **Custom question editor** with irrelevant / control / relevant / symptomatic types
- **Automated scoring**: peak delta, AUC, relevant-vs-control comparison
- **Export**: JSON session data and text examination report
- **Demo mode** for testing without hardware

## Requirements

- Windows 10/11
- Python 3.10+
- ZYTO Hand Cradle (FTDI `0403:6001`) — or use demo mode

```bash
pip install -r requirements.txt
```

Close the official ZYTO application before connecting (one program per COM port).

## Run

```bash
python polygraph_app.py
```

Or double-click `start_polygraph.bat`.

## Exam procedure

1. **Setup** — Enter subject info, connect Hand Cradle (or enable demo mode)
2. **Questions** — Load a template or write custom questions
3. **Exam** — Run 30s baseline, then start question chart collection
4. **Analysis** — Review per-question GSR metrics and overall assessment

## Scoring notes

This software records **GSR only**. A full field polygraph also charts respiration, cardiovascular activity, and movement. Scoring uses a simplified Control Question Technique (CQT) comparison:

- Peak skin conductance change (ΔΩ) during a 15-second response window
- Relevant-question responses compared to control-question averages
- Ratio ≥ 1.35 flagged as elevated

## Disclaimer

**Research and screening aid only.** This is not FDA-cleared, not a validated polygraph instrument, and must not be used as the sole basis for legal, employment, or medical decisions. Examiner training and proper procedure are required for any real-world use.

## Files

| File | Description |
|------|-------------|
| `polygraph_app.py` | Main GUI application |
| `exam_engine.py` | Exam timing and question flow |
| `analysis.py` | GSR response metrics and scoring |
| `cradle_reader.py` | Hand Cradle serial reader |
| `cradle_parser.py` | ZYTO serial protocol parser |
| `models.py` | Session and question data models |

## Related

- [zyto-hand-cradle-monitor](https://github.com/SEAS2025/zyto-hand-cradle-monitor) — underlying GSR hardware interface
