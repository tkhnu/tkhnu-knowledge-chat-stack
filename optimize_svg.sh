#!/bin/bash
# Optimize tkhnu logo.svg → tkhnu-logo.min.svg

INPUT="tkhnu logo.svg"
BACKUP="tkhnu-logo.backup.svg"
OUTPUT="tkhnu-logo.min.svg"

# Make backup
cp "$INPUT" "$BACKUP"

echo "🔒 Backup created: $BACKUP"

# 1) Scour cleanup (Python tool)
if command -v scour >/dev/null 2>&1; then
    scour -i "$INPUT" -o "$OUTPUT" \
      --enable-id-stripping \
      --enable-comment-stripping \
      --remove-metadata \
      --strip-xml-prolog \
      --shorten-ids \
      --indent=none \
      --set-precision=3
    echo "✅ Scour optimization done."
    INPUT="$OUTPUT"
else
    echo "⚠️ Scour not installed. Install with: pip install scour"
fi

# 2) SVGO minification (Node.js tool)
if command -v svgo >/dev/null 2>&1; then
    svgo "$INPUT" -o "$OUTPUT" --multipass --pretty=false
    echo "✅ SVGO minification done."
else
    echo "⚠️ SVGO not installed. Install with: npm i -g svgo"
fi

# Show size change
orig=$(du -h "$BACKUP" | cut -f1)
final=$(du -h "$OUTPUT" | cut -f1)
echo "📉 Reduced from $orig → $final"
