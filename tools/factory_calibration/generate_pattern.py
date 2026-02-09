#!/usr/bin/env python3
"""
Checkerboard Pattern Generator

Generates printable checkerboard calibration patterns in PDF/PNG format.

Usage:
  python generate_pattern.py --output checkerboard.pdf
  python generate_pattern.py --output checkerboard.png --format png

Author: EnhancedOpenPilot
Date: 2025-12-06
"""

import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import sys


def generate_checkerboard(width_squares: int, height_squares: int, square_size_mm: float, dpi: int = 300) -> Image:
  """
  Generate checkerboard pattern image.

  Args:
      width_squares: Number of squares horizontally
      height_squares: Number of squares vertically
      square_size_mm: Size of each square in millimeters
      dpi: Dots per inch for printing

  Returns:
      PIL Image with checkerboard pattern
  """
  # Convert mm to pixels at given DPI
  mm_to_inch = 1 / 25.4
  square_size_px = int(square_size_mm * mm_to_inch * dpi)

  # Image dimensions
  width_px = (width_squares + 1) * square_size_px
  height_px = (height_squares + 1) * square_size_px

  # Create image
  img = Image.new('RGB', (width_px, height_px), 'white')
  draw = ImageDraw.Draw(img)

  # Draw checkerboard
  for row in range(height_squares + 1):
    for col in range(width_squares + 1):
      # Alternate black/white
      if (row + col) % 2 == 0:
        color = 'black'
      else:
        color = 'white'

      x = col * square_size_px
      y = row * square_size_px
      draw.rectangle([x, y, x + square_size_px, y + square_size_px], fill=color, outline=None)

  # Add border
  border_px = square_size_px // 2
  bordered = Image.new('RGB', (width_px + 2 * border_px, height_px + 2 * border_px), 'white')
  bordered.paste(img, (border_px, border_px))

  # Add information text
  draw_bordered = ImageDraw.Draw(bordered)
  try:
    font = ImageFont.truetype("arial.ttf", square_size_px // 3)
  except:
    font = ImageFont.load_default()

  info_text = f"Checkerboard: {width_squares}x{height_squares} | Square: {square_size_mm}mm | Inner corners: {width_squares - 1}x{height_squares - 1}"
  text_bbox = draw_bordered.textbbox((0, 0), info_text, font=font)
  text_width = text_bbox[2] - text_bbox[0]
  text_x = (bordered.width - text_width) // 2
  text_y = border_px // 3

  draw_bordered.text((text_x, text_y), info_text, fill='black', font=font)

  return bordered


def main():
  parser = argparse.ArgumentParser(description='Generate checkerboard calibration pattern')
  parser.add_argument('--output', type=str, required=True, help='Output file (e.g., pattern.pdf or pattern.png)')
  parser.add_argument('--width', type=int, default=10, help='Number of squares horizontally (default: 10)')
  parser.add_argument('--height', type=int, default=7, help='Number of squares vertically (default: 7)')
  parser.add_argument('--square-mm', type=float, default=25.0, help='Square size in millimeters (default: 25mm)')
  parser.add_argument('--dpi', type=int, default=300, help='Print resolution in DPI (default: 300)')
  parser.add_argument('--format', type=str, choices=['pdf', 'png'], default=None, help='Output format (auto-detected from filename)')

  args = parser.parse_args()

  # Detect format from filename
  output_format = args.format
  if output_format is None:
    if args.output.endswith('.pdf'):
      output_format = 'pdf'
    elif args.output.endswith('.png'):
      output_format = 'png'
    else:
      print("❌ Cannot detect format from filename. Use --format or .pdf/.png extension")
      return 1

  print(f"\n🎨 Generating checkerboard pattern...")
  print(f"   Size: {args.width}x{args.height} squares")
  print(f"   Square size: {args.square_mm}mm")
  print(f"   Inner corners: {args.width - 1}x{args.height - 1}")
  print(f"   DPI: {args.dpi}")

  # Generate pattern
  img = generate_checkerboard(width_squares=args.width, height_squares=args.height, square_size_mm=args.square_mm, dpi=args.dpi)

  # Save
  if output_format == 'pdf':
    img.save(args.output, 'PDF', resolution=args.dpi)
  else:
    img.save(args.output, 'PNG', dpi=(args.dpi, args.dpi))

  print(f"\n✅ Pattern saved to: {args.output}")
  print(f"\n📏 Print instructions:")
  print(f"   - Print at {args.dpi} DPI (no scaling!)")
  print(f"   - Verify square size with ruler: {args.square_mm}mm ±0.5mm")
  print(f"   - Mount on flat rigid surface (foam board recommended)")
  print(f"   - Use in well-lit environment with minimal glare")

  return 0


if __name__ == "__main__":
  sys.exit(main())
