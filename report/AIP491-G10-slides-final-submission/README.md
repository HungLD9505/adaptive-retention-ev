# AIP491 G10 · Final submission

- PDF nộp: `AIP491-G10-slides-final.pdf`. 50 slide Beamer 16:9, tiếng Anh, kết thúc ở Q&A.
- PowerPoint để nhập vào Canva: `AIP491-G10-slides-final-Canva.pptx`. Mỗi trang là một ảnh PNG 1920 × 1080 nhằm giữ đúng công thức, bảng và biểu đồ của PDF. Nội dung trên trang là một đối tượng ảnh trong Canva. Speaker notes tiếng Việt là ghi chú gốc của PowerPoint. Việc Canva giữ notes tùy trình nhập.
- Bản luyện tập: build `rehearsal.tex` để xem slide xen kẽ speaker notes.
- [Thứ tự slide](PLAN-SLIDES.md), [nguồn công thức](FORMULA-SOURCES.md), [ghi chú hỏi đáp về backbone](QA-backbone.md).

## Build

Chạy trong thư mục này. Beamer dùng Latin Modern Roman từ style gốc và các ảnh trong `Images/`.

~~~powershell
tectonic -X compile --keep-logs main.tex
tectonic -X compile --keep-logs rehearsal.tex
Copy-Item main.pdf AIP491-G10-slides-final.pdf
~~~

Để xuất lại PPTX, cài PyMuPDF và python-pptx trong môi trường Python của bạn rồi chạy `python export_pptx.py` sau khi có PDF đúng tên. Chỉnh slide tại các file `parts/*.tex` và build lại để giữ đồng nhất PDF và PPTX.
