# AIP491 G10 — Defense slides checklist (Main Presentation)

Paste the content list of each part into its section below, one item per line as `- [ ] ...`.
Claude treats every line as a checklist item: an item is ticked `- [x]` only when it is on a slide, with its source written next to it.

## Rules (agreed 12/12)

1. No limit on the number of slides; the content decides.
2. The content list is not a slide list: related items may share one slide, never crammed.
3. Main Presentation only; no backup or rebuttal slides yet.
4. Every formula, number and method decision has a basis: thesis, implementation, experiment results or the original paper. Nothing invented.
5. Explain in the order Problem → Idea → Scientific basis → Method → Experiment → Conclusion.

## Deck

Full deck: `reports/defense-v2/AIP491-G10-slides.pdf` (main presentation, slide numbers as printed in the footer; speaker divider pages are not numbered).

## Way of working

- One part at a time, in speaker order. No parts in parallel.
- For each part: build the slides → independent check (numbers, claims, sources, order) → fix → send the PDF → wait for your OK → next part.
- When an item cannot be supported by the thesis, code, results or a paper, it is marked `- [!]` with the reason, and no content is invented for it.

---


## Part 1 — Nguyễn Hữu Đức: Research Motivation & Problem Formulation

Status: LOCKED (approved 12/12, wording fixes re-approved 13/12). PDF: reports/defense-v2/AIP491-G10-slides-part1.pdf

- [x] 1.1 Background — Bối cảnh thực tế của EV Charging — p2 · Thesis §1.1 (schematic)
- [x] 1.2 Motivation — Tại sao cần dự báo nhu cầu sạc? — p3 · Thesis §1.1; Hong & Fan 2016 — the thesis gives only these uses, no extra example was invented
- [x] 1.3 Problem Definition — Dự báo 24 giá trị điện năng theo giờ — p4 · Thesis §1.3, §2.1
- [x] 1.4 Cold-start Problem — Khó khăn khi trạm ít dữ liệu — p5 · Thesis §1.1, §2.1
- [x] 1.5 Existing Approaches — Các hướng giải quyết hiện có — p6 · Thesis §2.1, §2.3, §2.4; Hyndman & Koehler 2006
- [x] 1.6 Transfer Learning — Ý tưởng chuyển kiến thức từ Source — p7 · Thesis §1.1, §2.3
- [x] 1.7 Negative Transfer — Rủi ro khi chuyển kiến thức — p7 · Thesis §1.2, §2.3; Wang et al. 2019
- [x] 1.8 Retention & Adaptation — Ý tưởng giữ và thích nghi kiến thức — p8 · Thesis §1.1, §2.3; Li 2018; Kumar 2022; Bishop 2006
- [x] 1.9 Related Work — Transfer Learning trong EV — p9–p10 · Thesis §1.2, §2.5, Table 2.1; per-study findings from the original papers (Banda 2021; Narayana Gowda 2026; Ali et al. arXiv 2409.11862; Zafar 2025)
- [x] 1.10 Related Work — Retention & Regularization — p11 · Thesis §1.2, §2.3, §2.5
- [x] 1.11 Related Work — Foundation Models — p12 · Thesis §1.2, §2.4
- [x] 1.12 Research Gap — p13 · Thesis §1.2, §2.6
- [x] 1.13 Proposed Research Idea — p14 · Thesis §1.1, §4.1
- [x] 1.14 Research Questions — p15 · Thesis §1.3 (RQ3 shown as association, footnote §5.3.3)
- [x] 1.15 Research Objectives & Contributions — p16 · Thesis §1.4
- [x] 1.16 Research Scope — p17 · Thesis §1.5
- [x] 1.17 Overall Research Pipeline — p18 · Thesis §3, §4.1, Fig. 4.1, §5.1
- [x] 1.18 Development – Lock – Final — p19 · Thesis §4.1, §5.1
- [x] 1.19 Key Findings Preview — p20 · Thesis Abstract, §5.3, §6.1

## Part 2 — Trần Mạnh Hùng: Data Understanding, Processing & Experimental Protocol

Status: revised after review round 2 and independently checked (slide numbers = footer numbers of the full deck)


### A. Dataset & Data Understanding

- [x] 2.1 Overall Data Pipeline — slide 21
- [x] 2.2 Dataset Selection — Tại sao chọn hai bộ dữ liệu? — slide 22
- [x] 2.3 UrbanEV — Nguồn gốc, cấu trúc, đơn vị — slide 23
- [x] 2.4 CHARGED — Nguồn gốc, cấu trúc, sáu thành phố — slide 24
- [x] 2.5 So sánh UrbanEV và CHARGED — slide 22
- [x] 2.6 Station vs Site — slide 23, 24
- [x] 2.7 EDA — Busy vs Sparse Stations — slide 25
- [x] 2.8 EDA — Daily Demand Patterns — slide 26
- [x] 2.9 Cơ sở lựa chọn Same-city Source — slide 26

### B. Data Processing

- [x] 2.10 Raw Data — Dữ liệu ban đầu trông như thế nào? — slide 27
- [x] 2.11 Hourly Aggregation — slide 27
- [x] 2.12 Missing Values — slide 28
- [x] 2.13 Validity Mask — Phân biệt zero và missing — slide 28
- [x] 2.14 Station Exclusion Criteria — slide 29
- [x] 2.15 Duplicate Detection — slide 30
- [x] 2.16 Số lượng trạm trước và sau xử lý — slide 29

### C. Experimental Data Preparation

- [x] 2.17 Source / Development / Final Split — slide 31, 32
- [x] 2.18 Hash-based Assignment — slide 31
- [x] 2.19 Xử lý các trạm thuộc Final cũ — slide 32
- [x] 2.20 Temporal Split — Mốc T₀ — slide 33
- [x] 2.21 Cold-start Simulation — slide 34
- [x] 2.22 Bảy mức lịch sử k và cơ sở lựa chọn — slide 35
- [x] 2.23 Ba đơn vị báo cáo kết quả — UrbanEV, CHARGED Pool, CHARGED-SZH — slide 36

### D. Model Input Preparation

- [x] 2.24 Mean Absolute Scaling — Tại sao cần scaling? — slide 37
- [x] 2.25 Công thức Scaling và ví dụ tính toán — slide 37
- [x] 2.26 Historical Energy Input — slide 38
- [x] 2.27 Calendar Features — slide 38
- [!] 2.28 One-hot Encoding — slide 38 — [!] reason for one-hot is general reasoning, not from the thesis (labelled on slide)
- [x] 2.29 Input/Output Tensor hoàn chỉnh — slide 41
- [x] 2.30 Sliding Window — slide 39
- [x] 2.31 Số Training Pairs theo k — slide 40
- [x] 2.32 Tại sao Target-only không chạy ở k = 1? — slide 40

### E. Experimental Protocol

- [x] 2.33 Phân biệt k ngày, input 24 giờ và replay 90/92 ngày — slide 42
- [x] 2.34 Daily Replay — Prequential Evaluation — slide 42
- [x] 2.35 Scoring Mask — slide 43
- [x] 2.36 Ví dụ hoàn chỉnh từ dữ liệu đến một lượt dự báo và chấm điểm — slide 44, 48
- [x] 2.37 Data Leakage Prevention — slide 45
- [x] 2.38 Experimental Fairness — slide 46
- [x] 2.39 Selection Bias & Data Quality Limitations — slide 47
- [x] 2.40 Data Pipeline Summary — slide 48

## Part 3 — Lương Đức Hùng: Forecasting Models, Training, Transfer Learning & RQ1

Status: revised after review round 2 and independently checked (slide numbers = footer numbers of the full deck)


### A. Model Foundation

- [x] 3.1 Forecasting Model Requirements — slide 49
- [x] 3.2 Overall Model Architecture — slide 50
- [x] 3.3 Backbone và Forecast Head là gì? — slide 50
- [x] 3.4 GRU — Cơ chế hoạt động — slide 51
- [x] 3.5 GRU — Reset Gate và Update Gate — slide 51
- [x] 3.6 LSTM — Cơ chế hoạt động — slide 51
- [x] 3.7 DLinear — Trend và Seasonal Decomposition — slide 52
- [x] 3.8 So sánh GRU, LSTM và DLinear — slide 53
- [x] 3.9 Cơ sở lựa chọn ba Candidate Backbones — slide 53

### B. How the Model Learns

- [x] 3.10 Model Parameters — Model thực sự học cái gì? — slide 54
- [x] 3.11 Forward Pass — slide 54
- [x] 3.12 Forecast Head — slide 54
- [x] 3.13 Output Scaling & Non-negative Clipping — slide 54
- [x] 3.14 Forecast Loss — Masked MAE — slide 55
- [x] 3.15 Tại sao sử dụng MAE? — slide 55
- [x] 3.16 Đạo hàm của MAE — slide 56
- [x] 3.17 Subgradient tại sai số bằng 0 — slide 56
- [x] 3.18 Chain Rule — slide 57
- [x] 3.19 Backpropagation — slide 57
- [x] 3.20 Adam Optimizer — slide 58
- [x] 3.21 Ví dụ hoàn chỉnh một bước cập nhật trọng số — slide 59

### C. Transfer Learning

- [x] 3.22 Source Pretraining — slide 60
- [x] 3.23 Source Checkpoint — slide 60
- [x] 3.24 Những tham số nào được Transfer? — slide 61
- [x] 3.25 Những thành phần nào không được Transfer? — slide 61
- [x] 3.26 Target-only — M3 — slide 62
- [x] 3.27 Frozen Source — M5 — slide 62
- [x] 3.28 Plain Fine-tuning — M7 — slide 62
- [x] 3.29 Initial Training — slide 63
- [x] 3.30 Daily Online Updates — slide 63
- [x] 3.31 Optimizer State & Training Data Accumulation — slide 64

### D. Model Selection & Hyperparameter Tuning

- [x] 3.32 Tại sao cần Hyperparameter Tuning? — slide 65
- [x] 3.33 TPE — Cơ sở và nguyên lý — slide 66
- [x] 3.34 Optuna Search Space — slide 65
- [x] 3.35 Tuning Budget — slide 65
- [x] 3.36 Tuning Objective — slide 67
- [x] 3.37 Một Tuning Trial diễn ra như thế nào? — slide 67, 68
- [x] 3.38 Backbone Selection Results — slide 69
- [x] 3.39 Tại sao UrbanEV chọn DLinear? — slide 69
- [x] 3.40 Tại sao CHARGED chọn GRU? — slide 69
- [x] 3.41 Final Architecture — DLinear — slide 70
- [x] 3.42 Final Architecture — GRU — slide 71
- [x] 3.43 Tensor Dimensions & Parameter Counts — slide 70, 71
- [x] 3.44 Final Training Configurations — slide 72

### E. Baselines & Experimental Design

- [x] 3.45 Experimental Method Matrix — slide 73
- [x] 3.46 Daily Seasonal Naive — M1 — slide 73
- [x] 3.47 Weekly Seasonal Naive — M2 — slide 73
- [x] 3.48 Time-series Foundation Model — slide 74
- [x] 3.49 Chronos-2 — M11 — slide 74
- [x] 3.50 Zero-shot Forecasting Protocol — slide 74
- [x] 3.51 RQ1 Experimental Contrasts — slide 73
- [x] 3.52 Experimental Comparability — slide 75
- [x] 3.53 Final Experimental Setup — slide 75

### F. Metrics & Statistical Analysis

- [x] 3.54 MAE — Sai số tuyệt đối theo từng trạm — slide 76
- [x] 3.55 Tại sao không chỉ sử dụng MAE tuyệt đối? — slide 76
- [x] 3.56 Relative MAE — slide 77
- [x] 3.57 Geometric Mean — slide 77
- [x] 3.58 Paired Station-level Effect — slide 78
- [x] 3.59 Confidence Interval — slide 78
- [x] 3.60 Sign Test — slide 79
- [x] 3.61 Tại sao chọn Sign Test thay vì Wilcoxon? — slide 79
- [x] 3.62 Holm Correction — slide 80
- [x] 3.63 Statistical vs Practical Significance — slide 80

### G. RQ1 Results

- [x] 3.64 Overall RQ1 Results — slide 81
- [x] 3.65 Fine-tuning vs Seasonal Naive — slide 82
- [x] 3.66 Fine-tuning vs Target-only — slide 83
- [x] 3.67 Fine-tuning vs Frozen Source — slide 84
- [x] 3.68 Fine-tuning vs Chronos-2 — slide 85
- [x] 3.69 Ảnh hưởng của lượng lịch sử ban đầu — slide 86
- [x] 3.70 Interpretation & Experimental Limitations — slide 87
- [x] 3.71 RQ1 Answer — slide 88
- [x] 3.72 Transition to RQ2 — slide 88

## Part 4 — Nguyễn Mạnh Quyền: Retention, Adaptive Learning, RQ2, RQ3 & Conclusion

Status: revised after review round 2 and independently checked (slide numbers = footer numbers of the full deck)


### A. Scientific Foundation of Retention

- [x] 4.1 Motivation — Hạn chế tiềm ẩn của Plain Fine-tuning — slide 89
- [x] 4.2 Tại sao ít dữ liệu có thể làm Fine-tuning kém hiệu quả? — slide 89
- [x] 4.3 Retaining Source vs Learning Target — slide 90
- [x] 4.4 Freezing vs Regularization vs Fine-tuning — slide 90
- [x] 4.5 Regularization là gì? — slide 91
- [x] 4.6 Ordinary L2 Regularization — slide 91
- [x] 4.7 L2-SP — Paper gốc của Li et al. (2018) — slide 91
- [x] 4.8 Bằng chứng và giới hạn của nghiên cứu gốc — slide 91
- [x] 4.9 Tại sao lựa chọn L2-SP cho bài toán EV? — slide 92
- [x] 4.10 Probabilistic Interpretation — Prior quanh Source — slide 93

### B. Mathematical Formulation

- [x] 4.11 L2-SP Penalty — slide 94
- [x] 4.12 Ý nghĩa của từng ký hiệu — slide 94
- [x] 4.13 Ví dụ Penalty trên một trọng số — slide 95
- [x] 4.14 Full Training Loss — slide 94
- [x] 4.15 Gradient của L2-SP — slide 95
- [x] 4.16 Forecast Gradient và Retention Gradient — slide 95
- [x] 4.17 Ý nghĩa của λ — slide 96
- [x] 4.18 M5, M7 và M8 khác nhau như thế nào? — slide 97

### C. Lambda Selection

- [x] 4.19 Tại sao không tự chọn λ bằng cảm tính? — slide 98
- [x] 4.20 Lambda Selection Pipeline — slide 98
- [x] 4.21 Bracketing — Ý tưởng xác định vùng tìm kiếm — slide 99
- [x] 4.22 Lower Boundary — slide 99, 100
- [x] 4.23 Upper Boundary — slide 99, 100
- [x] 4.24 Cơ sở thống kê và giới hạn của Bracketing — slide 99, 100
- [x] 4.25 Logarithmic Grid Search — slide 101
- [!] 4.26 Căn cứ của Search Range và Grid Density — slide 101 — [!] grid density: only basis is the compute budget (App. B); denser grid not checked
- [x] 4.27 One-standard-error Rule — slide 102
- [x] 4.28 Ví dụ tính toán One-SE — slide 102, 103
- [x] 4.29 Tổng hợp qua ba Development Seeds — slide 104
- [x] 4.30 Selected Lambda Values — slide 104
- [x] 4.31 Nhận xét về λ trên hai dataset — slide 104

### D. Fixed & Adaptive Retention

- [x] 4.32 Fixed L2-SP — M8 — slide 105
- [x] 4.33 Hạn chế tiềm ẩn của Fixed λ — slide 105
- [x] 4.34 Tại sao nghiên cứu Adaptive λ? — slide 105
- [x] 4.35 Initial History k vs Accumulated History n — slide 106
- [x] 4.36 Adaptive L2-SP — M9 — slide 106
- [!] 4.37 Log-log Interpolation — Cơ sở lựa chọn — slide 106 — [!] log–log interpolation: thesis gives properties only, no derivation, no other shape compared
- [x] 4.38 Công thức nội suy — slide 106
- [x] 4.39 Ví dụ tính λ tại ngày thứ 10 — slide 107
- [x] 4.40 So sánh λ schedule của M7, M8 và M9 — slide 108
- [x] 4.41 Adaptive Training Pipeline — slide 109
- [x] 4.42 Cross-dataset λ — M8′ — slide 110
- [x] 4.43 Oracle λ — M10 — slide 110
- [x] 4.44 Locked Methods vs Retrospective Analysis — slide 111

### E. RQ2 Results

- [x] 4.45 RQ2 Experimental Contrasts — slide 111
- [x] 4.46 Fixed L2-SP vs Plain Fine-tuning — slide 112
- [x] 4.47 Fixed L2-SP vs Frozen Source — slide 112
- [x] 4.48 Adaptive L2-SP vs Fixed L2-SP — slide 113
- [x] 4.49 Adaptive L2-SP vs Plain Fine-tuning — Descriptive — slide 113
- [x] 4.50 Cross-dataset λ Results — slide 114
- [x] 4.51 Oracle Results — slide 114
- [x] 4.52 Lambda Sensitivity Curves — slide 115
- [x] 4.53 Tại sao Lambda Selection chọn penalty quá mạnh? — slide 116
- [x] 4.54 Phân tích giới hạn của phương pháp — slide 116
- [x] 4.55 RQ2 Answer — slide 117

### F. RQ3 — Station-level Analysis

- [x] 4.56 Motivation — Tại sao phải phân tích từng trạm? — slide 118
- [x] 4.57 Negative Transfer — slide 118
- [x] 4.58 Phân bố Transfer Benefits — slide 119
- [x] 4.59 Transfer Gain — slide 119
- [x] 4.60 Retention Gain — slide 119
- [x] 4.61 Station Feature Selection — slide 120
- [x] 4.62 Mean Demand — slide 120
- [x] 4.63 Coefficient of Variation — slide 120
- [x] 4.64 Zero-hour Share — slide 120
- [x] 4.65 Source Profile Similarity — slide 120
- [x] 4.66 Spearman Rank Correlation — slide 121
- [x] 4.67 Cách đọc hệ số tương quan với Gain — slide 121
- [x] 4.68 RQ3 Statistical Protocol — slide 122
- [x] 4.69 Transfer Gain Results — slide 123
- [x] 4.70 Retention Gain Results — slide 124
- [x] 4.71 Cross-dataset Sign Consistency — slide 125
- [x] 4.72 CHARGED-SZH Analysis — slide 123
- [x] 4.73 Association vs Prediction vs Causation — slide 126
- [x] 4.74 RQ3 Answer — slide 127

### G. Discussion & Conclusion

- [x] 4.75 Component Comparison — Ablation — slide 128
- [x] 4.76 Failure Modes — slide 131
- [x] 4.77 Comparison with Existing Research — slide 129
- [x] 4.78 Experimental Deviations — slide 130
- [x] 4.79 Research Limitations — slide 131
- [x] 4.80 Practical Implications — slide 132
- [x] 4.81 Future Work — slide 132
- [x] 4.82 Final Answers to Three RQs — slide 133
- [x] 4.83 Research Contributions Revisited — slide 134
- [x] 4.84 Final Conclusion — slide 134
- [x] 4.85 Thank You — slide 135
