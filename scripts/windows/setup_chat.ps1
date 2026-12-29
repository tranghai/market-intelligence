# Chuẩn bị nơi lưu lịch sử chat: một không gian riêng (tenant) và người dùng của bạn, rồi ghi hai mã đó vào .env.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_chat.ps1
# Chạy lại nhiều lần được: đã có thì giữ nguyên. Người dùng là người đã duyệt nguồn dữ liệu gần nhất.
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")

$user = EnvValue "MI_USER_ID"
if (-not $user) { $user = Q "SELECT reviewed_by FROM catalog.license_reviews WHERE reviewed_by IS NOT NULL ORDER BY reviewed_at DESC LIMIT 1" }
if (-not $user) { throw "Chưa có người dùng nào trong database. Duyệt một nguồn dữ liệu trước (docs/RUN.md, Before the first fetch)." }
$tenant = EnvValue "MI_TENANT_ID"
if (-not $tenant) {
    Q "INSERT INTO core.tenants (code, name) VALUES ('personal', 'Cá nhân') ON CONFLICT (code) DO NOTHING" | Out-Null
    $tenant = Q "SELECT tenant_id FROM core.tenants WHERE code = 'personal'"
}
Q "INSERT INTO core.tenant_memberships (tenant_id, user_id, role) VALUES ('$tenant', '$user', 'owner') ON CONFLICT DO NOTHING" | Out-Null

$new = [regex]::Replace($envText, "(?m)^\s*(MI_TENANT_ID|MI_USER_ID)=.*(\r?\n)?", "")
if ($new.Length -gt 0 -and -not $new.EndsWith("`n")) { $new += "`r`n" }
$new += "MI_TENANT_ID=$tenant`r`nMI_USER_ID=$user`r`n"
if ((EnvValue "MI_TENANT_ID") -ne $tenant -or (EnvValue "MI_USER_ID") -ne $user) {
    [IO.File]::WriteAllText($envPath, $new, $utf8)
    Write-Host "Đã ghi MI_TENANT_ID và MI_USER_ID vào .env."
}
Write-Host "Lịch sử chat sẵn sàng. Mở chat: python -m mi chat" -ForegroundColor Green
