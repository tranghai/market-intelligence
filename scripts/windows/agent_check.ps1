# Chấm agent bằng 50 câu golden, tính chi phí và ROI, chấm RAGAS 5 câu văn bản. Không sửa dữ liệu.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\agent_check.ps1
#   thêm -Resume "logs\agent_check_....jsonl" để chạy tiếp lần trước bị dừng; -MinutesByHand 40 khi đã phỏng vấn
# Mất khoảng 60 đến 110 phút với máy chủ model miễn phí. Qdrant phải chạy được (script tự bật Docker).
param([string]$Repo, [string]$Resume, [double]$MinutesByHand)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
StartLog "agent_check"
$answers = if ($Resume) { $Resume } else { $log -replace "\.txt$", ".jsonl" }

if (-not (StartServices -Qdrant)) { Say "DỪNG: Qdrant hoặc MinIO chưa chạy." "Red"; exit 1 }
Say "== 1. Hỏi và chấm từng câu ==" "Cyan"
Exec "python" @("-m", "mi", "agent-check", "--judge", "--keep", $answers, "--resume") | Out-Null
Say "== 2. Hỏi lại các câu model không trả lời ==" "Cyan"
Exec "python" @("-m", "mi", "agent-check", "--judge", "--keep", $answers, "--resume") | Out-Null
Say "== 3. Chi phí và ROI ==" "Cyan"
$cost = @("-m", "mi", "cost", $answers)
if ($MinutesByHand) { $cost += @("--minutes-by-hand", $MinutesByHand.ToString([Globalization.CultureInfo]::InvariantCulture)) }
Exec "python" $cost | Out-Null
Say "== 4. RAGAS ==" "Cyan"
Exec "python" @("-m", "pip", "install", "-q", "--only-binary=:all:", "ragas==0.4.4") | Out-Null
Exec "python" @("-m", "mi", "ragas", $answers) | Out-Null
Say "Gửi lại hai file: $log và $answers" "Cyan"
