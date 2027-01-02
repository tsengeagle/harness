#!/bin/sh
# 部署之後確認線上的網站就是這次打包的。在剛部署的前端映像裡執行，由部署的 job 呼叫。
# 前提：靜態網站的映像，說明書在網站根目錄的 manual/，打包的 .js 裡有這次的提交：
#   docker run --rm -i <映像> sh -s -- <網址> <提交> < harness-core/manual/check-online.sh
# 只讀取、不登入。映像裡的檔案就是「這次打包的內容」，拿它和線上的逐個比對。
# nginx 對不存在的網址會回首頁（200），所以一律比內容，不看狀態碼。
url="${1%/}"
commit="$2"
root="${3:-/usr/share/nginx/html}"
cd "$root" || exit 2
problems=0
problem() { echo "  $1"; problems=$((problems + 1)); }
same() { curl -fsS --max-time 30 "$url/$1" 2>/dev/null | cmp -s - "$1"; }

# 剛換上新的容器，等一下才會全部生效
tries=0
until same index.html || [ "$tries" -ge "${CHECK_RETRIES:-12}" ]; do tries=$((tries + 1)); sleep 5; done

# 1. 線上的版本是這次部署的提交
code=$(grep -lF "$commit" ./*.js)
[ -n "$commit" ] && [ -n "$code" ] || { problem "映像裡找不到提交 $commit"; code=; }
for file in index.html $code; do
  same "${file#./}" || problem "${file#./}：線上的版本不是這次部署的 $commit"
done

# 2. 說明書的網頁與截圖，線上的和這次打包的相同
files=$(find manual -type f | sort)
[ -f manual/index.html ] || problem "映像裡沒有說明書的入口 manual/index.html"
for file in $files; do
  same "$file" || problem "$file：線上的和這次打包的不同"
done

# 3. 入口列出每一頁；每一頁的連結與圖都存在（內容上面比過了）
for page in manual/*.html; do
  name=${page#manual/}
  [ "$name" = index.html ] || grep -qF "href=\"$name" manual/index.html || problem "manual/index.html：沒有列出 $name"
  for link in $(grep -oE '(href|src)="[^"#]+' "$page" | sed 's/^[a-z]*="//' | sort -u); do
    case "$link" in
      http://*|https://*|data:*|/*) ;;
      *) [ -f "manual/$link" ] || problem "$page：連結打不開 $link" ;;
    esac
  done
done

# 4. 瀏覽器每次都要檢查有沒有新版本
for path in manual/ manual/index.html; do
  curl -fsSI --max-time 30 "$url/$path" 2>/dev/null | tr -d '\r' | grep -iqE '^cache-control:.*no-cache' \
    || problem "/$path：沒有 Cache-Control: no-cache，瀏覽器可能顯示舊的說明書"
done

if [ "$problems" -gt 0 ]; then
  echo "新版本已經部署，但線上檢查有 $problems 個問題。"
  exit 1
fi
echo "線上檢查通過：提交 $commit，說明書 $(ls manual/*.html | wc -l) 頁、共 $(echo "$files" | wc -l) 個檔案。"
