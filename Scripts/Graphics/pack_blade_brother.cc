// Repack the indexed, vertically stacked editable frames with Yaze's native CHR codec.
#include "app/emu/render/render_context.h"
#include <png.h>

#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace fs = std::filesystem;

static void Write(const fs::path& path, const std::vector<uint8_t>& bytes) {
  std::ofstream file(path, std::ios::binary);
  file.exceptions(std::ios::failbit | std::ios::badbit);
  file.write(reinterpret_cast<const char*>(bytes.data()), bytes.size());
}

int main(int argc, char** argv) try {
  if (argc != 2) throw std::runtime_error("Pass swiftblade.png or waveblade.png");
  fs::path path(argv[1]);
  png_image image{};
  image.version = PNG_IMAGE_VERSION;
  if (!png_image_begin_read_from_file(&image, path.c_str()))
    throw std::runtime_error(image.message);
  const int bands = image.height == 336 ? 2 : 1;
  if (image.width != 64 || image.height != 320 + 8 * bands || !(image.format & PNG_FORMAT_FLAG_COLORMAP))
    throw std::runtime_error("Expected ten stacked 64 x 32 indexed poses and a swatch strip per OBJ row");
  // libpng may reorder a simplified colormap. The bottom strip maps each returned
  // byte back to its actual OBJ index, including visually identical palette entries.
  image.format = PNG_FORMAT_RGBA_COLORMAP;
  std::vector<uint8_t> pixels(PNG_IMAGE_SIZE(image)), palette(PNG_IMAGE_COLORMAP_SIZE(image));
  if (!png_image_finish_read(&image, nullptr, pixels.data(), 0, palette.data()))
    throw std::runtime_error(image.message);
  png_image_free(&image);
  std::array<std::array<int,256>,2> indices;
  for (int band = 0; band < bands; ++band) {
    indices[band].fill(-1);
    for (int i = 0; i < 16; ++i) indices[band][pixels[(320 + 8 * band) * 64 + i * 4]] = i;
    indices[band][pixels[320 * 64]] = 0;  // Both bands share the transparent PNG index.
  }
  std::vector<std::array<uint8_t,64>> tiles;
  std::vector<uint8_t> poses;
  for (int y = 0; y < 320; y += 8) {
    for (int x = 0; x < 64; x += 8) {
      std::array<uint8_t,64> tile;
      for (int row = 0; row < 8; ++row)
        for (int col = 0; col < 8; ++col) {
          const int band = bands == 2 ? (y % 32) / 16 : 0;
          int index = indices[band][pixels[(y + row) * 64 + x + col]];
          if (index < 0) throw std::runtime_error("Pixel missing from palette strip");
          tile[row * 8 + col] = index;
        }
      auto pos = std::find(tiles.begin(), tiles.end(), tile);
      size_t id = pos - tiles.begin();
      if (pos == tiles.end()) tiles.push_back(tile);
      if (id >= 256) throw std::runtime_error("Pose table exceeds one-byte tile indices");
      poses.push_back(static_cast<uint8_t>(id));
    }
  }
  std::vector<uint8_t> linear;
  for (const auto& tile : tiles) linear.insert(linear.end(), tile.begin(), tile.end());
  Write(path.replace_extension(".4bpp"), yaze::emu::render::ConvertLinear8bppToPlanar4bpp(linear));
  // The widest sweep displays four dedicated outer cells. Keep the ordinary
  // outer cells at pose 8 so the whole next visible change fits one VBlank.
  std::vector<uint8_t> rim;
  for (int row = 0; row < 4; ++row)
    for (int col : {0, 1, 6, 7}) {
      const int cell = row * 8 + col;
      rim.push_back(poses[9 * 32 + cell]);
      poses[9 * 32 + cell] = poses[8 * 32 + cell];
    }
  for (int old = 0; old < 10; ++old)
    for (int next : {(old + 1) % 10, 0, 1, 2}) {
      if (old > 1 && old < 9 && next != old + 1) continue;
      int changed = 0;
      for (int cell = 0; cell < 32; ++cell)
        changed += poses[old * 32 + cell] != poses[next * 32 + cell];
      if (changed > 20) throw std::runtime_error("Transition exceeds 20 changed characters");
    }
  Write(path.replace_extension(".rim"), rim);
  Write(path.replace_extension(".poses"), poses);
  return 0;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 1;
}
