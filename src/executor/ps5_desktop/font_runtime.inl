// SPDX-License-Identifier: GPL-2.0-or-later
// PS5 Font/FontFt ABI: reference libFont.cpp/libFontFt.cpp. Actual glyphs and
// metrics come from FreeType, never fabricated nonzero handles/geometry.

constexpr std::string_view Ps5FontNids[] = {
    "whrS4oksXc4", "h6hIgxXEiEc", "oM+XCzVG3oM", "Xx974EW-QFY",
    "nWrfPI4Okmg", "n590hj5Oe-k", "FXP359ygujs", "WaSFJoRWXaI",
    "exAxkyVLt0s", "SsRbbCiWoGw", "mz2iTY0MK4A", "KXUpebrFk1U",
    "cKYtVmeSTcw", "JzCH3SCFnAU", "vzHs3C8lWJk", "3OdRkSjOcog",
    "1QjhKxrsOB8", "Z2cdsqJH+5k", "N1EBMeGhf7E", "6vGCkkQJOcI",
    "8h-SOB-asgk", "imxVx8lm+KM", "3BrWWFU+4ts", "L97d+3OgMlE",
    "IQtleGLL5pQ", "gdUCnU0gHdI", "vRxf4d0ulPs", "3G4zhgKuxE8",
    "kAenWy1Zw5o", "i6UNdSig1uE",
};

bool IsPs5FontNid(const std::string_view nid) {
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (nid.size() == Lsx4::Ps5Desktop::ExactNidBytes) {
        static constexpr auto index = Lsx4::Ps5Desktop::MakeExactNidIndex(Ps5FontNids);
        return index.Find(nid) != index.NotFound;
    }
#endif
    return std::ranges::contains(Ps5FontNids, nid);
}

enum class Ps5FontKind { LibrarySelection, RendererSelection, Library, Renderer, Face };
struct Ps5FontResource {
    Ps5FontKind kind{};
    std::uint64_t library{}, renderer{};
    std::vector<unsigned char> bytes;
    FT_Face face{};
    float scale_x{16}, scale_y{16}, render_x{16}, render_y{16};
    std::int32_t attribute{};
    ~Ps5FontResource() { if (face) FT_Done_Face(face); }
};
struct Ps5FontService {
    std::mutex mutex;
    FT_Library engine{};
    std::map<std::uint64_t, std::shared_ptr<Ps5FontResource>> objects;
} g_ps5_fonts;

void ResetGuestFonts() {
    const std::lock_guard lock{g_ps5_fonts.mutex};
    g_ps5_fonts.objects.clear(); // Faces must retire before their FT_Library.
    if (g_ps5_fonts.engine) FT_Done_FreeType(g_ps5_fonts.engine);
    g_ps5_fonts.engine = nullptr;
}

struct Ps5FontSurface {
    std::uint64_t buffer{};
    std::int32_t pitch{};
    std::int8_t pixel_size{};
    std::uint8_t reserved[3]{};
    std::int32_t width{}, height{};
    std::uint32_t x0{}, y0{}, x1{}, y1{};
    std::uint32_t system_use[22]{};
};
static_assert(sizeof(Ps5FontSurface) == 128);
struct Ps5FontMetrics {
    float width{}, height{}, bearing_x{}, bearing_y{}, advance{};
    float vertical_x{}, vertical_y{}, vertical_advance{};
};
static_assert(sizeof(Ps5FontMetrics) == 32);

// Called only while g_ps5_fonts.mutex is held. Every face owns the entire
// validated guest copy for FT_New_Memory_Face's complete lifetime.
bool LoadPs5FontFace(Ps5FontResource& resource) {
    if (resource.bytes.empty() || resource.bytes.size() > 32u*1024u*1024u) return false;
    if (!g_ps5_fonts.engine && FT_Init_FreeType(&g_ps5_fonts.engine)) return false;
    return FT_New_Memory_Face(g_ps5_fonts.engine, resource.bytes.data(),
        static_cast<FT_Long>(resource.bytes.size()), 0, &resource.face) == 0;
}

bool LoadPs5SystemFont(Ps5FontResource& resource) {
    // Explicit host-font substitution for firmware font sets. Real outlines,
    // not invented geometry; external game fonts are always preferred by callers.
    constexpr const char* paths[]{"/system/fonts/NotoSans-Regular.ttf",
                                  "/system/fonts/Roboto-Regular.ttf"};
    for (const auto path : paths) {
        auto* stream = std::fopen(path, "rb");
        if (!stream) continue;
        std::fseek(stream, 0, SEEK_END);
        const auto size = std::ftell(stream);
        std::rewind(stream);
        if (size > 0 && size <= 32*1024*1024) {
            resource.bytes.resize(static_cast<std::size_t>(size));
            const bool read = std::fread(resource.bytes.data(), 1, resource.bytes.size(), stream) == resource.bytes.size();
            std::fclose(stream);
            if (read && LoadPs5FontFace(resource)) return true;
        } else std::fclose(stream);
        resource.bytes.clear();
    }
    return false;
}

bool TryGuestFontOperation(const std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    if (!IsPs5FontNid(symbol)) return false;
    constexpr std::uint32_t Invalid = 0x80460002, Memory = 0x80460003;
    constexpr std::uint32_t InvalidLibrary = 0x80460004, InvalidFont = 0x80460005;
    constexpr std::uint32_t OpenFailed = 0x80460036, NoFontSet = 0x80460031;
    const auto& a = request.integer_arguments;
    result = OrbisError(Invalid);
    const std::lock_guard lock{g_ps5_fonts.mutex};
    const auto find = [&](const std::uint64_t handle, const Ps5FontKind kind) {
        const auto at = g_ps5_fonts.objects.find(handle);
        return at != g_ps5_fonts.objects.end() && at->second->kind == kind
            ? at->second : std::shared_ptr<Ps5FontResource>{};
    };
    const auto publish = [&](std::shared_ptr<Ps5FontResource> object, std::uint64_t out) {
        std::uint64_t handle{};
        if (!TryAllocateLibcHeap(16, 16, handle, request.guest_stack)) return false;
        const std::uint64_t tag[]{0x505335464f4e5400ull, static_cast<std::uint64_t>(object->kind)};
        if (!TryWriteGuestBytes(handle, tag, sizeof(tag)) || (out && !TryWriteGuestU64(out, handle))) {
            FreeLibcHeap(handle, request.guest_stack); return false;
        }
        g_ps5_fonts.objects.emplace(handle, std::move(object));
        result = out ? 0 : handle;
        return true;
    };
    if (symbol == "whrS4oksXc4") {
        std::array<std::uint64_t,8> descriptor{};
        std::uint64_t destroy_object{};
        if (!TryReadGuestValue(request.guest_stack + 8, destroy_object)) {
            result = OrbisError(Memory); return true;
        }
        descriptor[0] = 1ull | (static_cast<std::uint64_t>(static_cast<std::uint32_t>(a[2])) << 32);
        descriptor[1]=a[1]; descriptor[2]=a[4]; descriptor[3]=a[3];
        descriptor[4]=a[5]; descriptor[5]=destroy_object;
        result = TryWriteGuestBytes(a[0], descriptor.data(), sizeof(descriptor)) ? 0 : OrbisError(Memory);
        return true;
    }
    if (symbol == "h6hIgxXEiEc") {
        const std::uint16_t type = 0;
        result = TryWriteGuestBytes(a[0], &type, sizeof(type)) ? 0 : OrbisError(Memory);
        return true;
    }
    if (symbol == "oM+XCzVG3oM" || symbol == "Xx974EW-QFY") {
        auto object=std::make_shared<Ps5FontResource>();
        object->kind=symbol=="oM+XCzVG3oM"?Ps5FontKind::LibrarySelection:Ps5FontKind::RendererSelection;
        if (!publish(std::move(object),0)) result=OrbisError(Memory);
        return true;
    }
    if (symbol=="nWrfPI4Okmg" || symbol=="n590hj5Oe-k" || symbol=="WaSFJoRWXaI") {
        const bool renderer=symbol=="WaSFJoRWXaI";
        const auto out=symbol=="nWrfPI4Okmg"?a[2]:a[3];
        std::array<std::uint64_t,8> descriptor{};
        if (!out || !TryReadGuestValue(a[0],descriptor) ||
            !find(a[1],renderer?Ps5FontKind::RendererSelection:Ps5FontKind::LibrarySelection)) return true;
        auto object=std::make_shared<Ps5FontResource>();
        object->kind=renderer?Ps5FontKind::Renderer:Ps5FontKind::Library;
        if (!publish(std::move(object),out)) result=OrbisError(Memory);
        return true;
    }
    if (symbol=="SsRbbCiWoGw" || symbol=="mz2iTY0MK4A") {
        result=find(a[0],Ps5FontKind::Library)?0:OrbisError(InvalidLibrary);return true;
    }
    if (symbol=="FXP359ygujs" || symbol=="exAxkyVLt0s" || symbol=="vzHs3C8lWJk") {
        std::uint64_t handle=a[0];const bool by_reference=symbol!="vzHs3C8lWJk";
        if (by_reference && !TryReadGuestValue(a[0],handle)) {result=OrbisError(Memory);return true;}
        const auto kind=symbol=="FXP359ygujs"?Ps5FontKind::Library:
            symbol=="exAxkyVLt0s"?Ps5FontKind::Renderer:Ps5FontKind::Face;
        if (!find(handle,kind)) return true;
        for (const auto& [id,object]:g_ps5_fonts.objects)
            if (id!=handle && (object->library==handle || object->renderer==handle)) return true;
        if (by_reference && !TryWriteGuestU64(a[0],0)) {result=OrbisError(Memory);return true;}
        g_ps5_fonts.objects.erase(handle);FreeLibcHeap(handle,request.guest_stack);result=0;return true;
    }
    if (symbol=="KXUpebrFk1U" || symbol=="cKYtVmeSTcw" || symbol=="JzCH3SCFnAU") {
        auto object=std::make_shared<Ps5FontResource>();object->kind=Ps5FontKind::Face;
        const bool instance=symbol=="JzCH3SCFnAU";
        const auto output=instance?a[2]:a[4];
        if (!output) return true;
        if (instance) {
            const auto source=find(a[0],Ps5FontKind::Face);
            if (!source) {result=OrbisError(InvalidFont);return true;}
            object->bytes=source->bytes;object->library=source->library;
            object->scale_x=source->scale_x;object->scale_y=source->scale_y;
            object->render_x=source->render_x;object->render_y=source->render_y;
        } else {
            if (!find(a[0],Ps5FontKind::Library)) {result=OrbisError(InvalidLibrary);return true;}
            object->library=a[0];
            if (symbol=="KXUpebrFk1U") {
                if (!a[2] || a[2]>32u*1024u*1024u) return true;
                object->bytes.resize(static_cast<std::size_t>(a[2]));
                if (!TryReadGuestBytes(a[1],object->bytes.data(),object->bytes.size())) {
                    result=OrbisError(Memory);return true;
                }
            } else if (!LoadPs5SystemFont(*object)) {result=OrbisError(NoFontSet);return true;}
        }
        if (!object->face && !LoadPs5FontFace(*object)) {result=OrbisError(OpenFailed);return true;}
        if (!publish(std::move(object),output)) result=OrbisError(Memory);
        return true;
    }
    if (symbol=="gdUCnU0gHdI") {
        Ps5FontSurface surface{};surface.buffer=a[1];surface.pitch=static_cast<std::int32_t>(a[2]);
        surface.pixel_size=static_cast<std::int8_t>(a[3]);surface.width=static_cast<std::int32_t>(a[4]);
        surface.height=static_cast<std::int32_t>(a[5]);
        if (surface.width<0 || surface.height<0 || surface.pitch<0 ||
            surface.pixel_size<1 || surface.pixel_size>4) return true;
        surface.x1=surface.width;surface.y1=surface.height;
        result=TryWriteGuestBytes(a[0],&surface,sizeof(surface))?0:OrbisError(Memory);return true;
    }
    if (symbol=="vRxf4d0ulPs") {
        Ps5FontSurface surface{};
        if (!TryReadGuestValue(a[0],surface)) {result=OrbisError(Memory);return true;}
        surface.x0=std::min<std::uint64_t>(a[1],std::max(surface.width,0));
        surface.y0=std::min<std::uint64_t>(a[2],std::max(surface.height,0));
        surface.x1=std::min<std::uint64_t>(a[3],std::max(surface.width,0));
        surface.y1=std::min<std::uint64_t>(a[4],std::max(surface.height,0));
        result=TryWriteGuestBytes(a[0],&surface,sizeof(surface))?0:OrbisError(Memory);return true;
    }
    const auto font=find(a[0],Ps5FontKind::Face);
    if (!font) {result=OrbisError(InvalidFont);return true;}
    if (symbol=="3OdRkSjOcog" || symbol=="1QjhKxrsOB8" || symbol=="Z2cdsqJH+5k") {
        if (symbol=="3OdRkSjOcog") {
            if (!find(a[1],Ps5FontKind::Renderer)) return true;font->renderer=a[1];
        } else if (symbol=="1QjhKxrsOB8") font->renderer=0;
        else if (!find(font->renderer,Ps5FontKind::Renderer)) return true;
        result=0;return true;
    }
    const auto fp=[&](size_t index) {
        const auto bits=static_cast<std::uint32_t>(request.floating_arguments[index]);
        float value{};std::memcpy(&value,&bits,sizeof(value));return value;
    };
    if (symbol=="N1EBMeGhf7E" || symbol=="6vGCkkQJOcI") {
        const auto x=fp(0),y=fp(1);
        if (!std::isfinite(x)||!std::isfinite(y)||x<=0||y<=0||x>4096||y>4096) return true;
        if (symbol=="N1EBMeGhf7E") {font->scale_x=x;font->scale_y=y;}
        else {font->render_x=x;font->render_y=y;}result=0;return true;
    }
    if (symbol=="8h-SOB-asgk") {
        if (a[2]&&!TryWriteGuestBytes(a[2],&font->attribute,sizeof(font->attribute))) {result=OrbisError(Memory);return true;}
        font->attribute=static_cast<std::int32_t>(a[1]);result=0;return true;
    }
    const bool render=symbol=="IQtleGLL5pQ" || symbol=="3G4zhgKuxE8" || symbol=="kAenWy1Zw5o" || symbol=="i6UNdSig1uE";
    const auto sx=render?font->render_x:font->scale_x, sy=render?font->render_y:font->scale_y;
    if (FT_Set_Char_Size(font->face,static_cast<FT_F26Dot6>(sx*64),static_cast<FT_F26Dot6>(sy*64),72,72)) return true;
    if (symbol=="imxVx8lm+KM" || symbol=="3BrWWFU+4ts") {
        const auto& m=font->face->size->metrics;
        const float layout[]{symbol=="imxVx8lm+KM"?m.ascender/64.0f:sx/2,
            symbol=="imxVx8lm+KM"?m.height/64.0f:sx,0};
        result=TryWriteGuestBytes(a[1],layout,sizeof(layout))?0:OrbisError(Memory);return true;
    }
    if (FT_Load_Char(font->face,static_cast<FT_ULong>(a[1]),FT_LOAD_DEFAULT)) return true;
    const auto& m=font->face->glyph->metrics;
    const Ps5FontMetrics metrics{m.width/64.0f,m.height/64.0f,m.horiBearingX/64.0f,m.horiBearingY/64.0f,
        m.horiAdvance/64.0f,m.vertBearingX/64.0f,m.vertBearingY/64.0f,m.vertAdvance/64.0f};
    if (symbol=="L97d+3OgMlE" || symbol=="IQtleGLL5pQ") {
        result=TryWriteGuestBytes(a[2],&metrics,sizeof(metrics))?0:OrbisError(Memory);return true;
    }
    // ABI: handle, code, surface, XMM0=x, XMM1=y, metrics, render_result.
    Ps5FontSurface surface{};
    if (!TryReadGuestValue(a[2],surface)) {result=OrbisError(Memory);return true;}
    const auto x=fp(0),y=fp(1);
    if (!std::isfinite(x)||!std::isfinite(y)||std::abs(x)>1048576||std::abs(y)>1048576 ||
        surface.width<0||surface.height<0||surface.width>16384||surface.height>16384||
        surface.pitch<0||surface.pixel_size<1||surface.pixel_size>4||
        static_cast<std::uint64_t>(surface.pitch)<static_cast<std::uint64_t>(surface.width)*surface.pixel_size) return true;
    // Non-null render-result describes persistent guest bitmap ownership and is
    // not yet implemented. Fail closed BEFORE modifying any pixels.
    if (a[4]) return true;
    if (FT_Render_Glyph(font->face->glyph,FT_RENDER_MODE_NORMAL)) return true;
    const auto& bitmap=font->face->glyph->bitmap;
    if (bitmap.pixel_mode!=FT_PIXEL_MODE_GRAY || bitmap.width>4096 || bitmap.rows>4096) return true;
    const auto left=static_cast<std::int64_t>(std::floor(x))+font->face->glyph->bitmap_left;
    const auto top=static_cast<std::int64_t>(std::floor(y))-font->face->glyph->bitmap_top;
    const auto byte_count=static_cast<std::uint64_t>(surface.pitch)*surface.height;
    if (byte_count>256u*1024u*1024u || !surface.buffer ||
        surface.buffer>std::numeric_limits<std::uint64_t>::max()-byte_count) return true;
    // Validate the complete destination under the established runtime range
    // lock, retaining that lease throughout rasterization/publication.
    const std::lock_guard memory_lock{g_runtime.mutex};
    if (!HasAccessLocked(surface.buffer,byte_count,LSX4_PS5_GUEST_READ|LSX4_PS5_GUEST_WRITE) ||
        (a[3]&&!HasAccessLocked(a[3],sizeof(metrics),LSX4_PS5_GUEST_WRITE))) {
        result=OrbisError(Memory);return true;
    }
    for (std::uint32_t row=0;row<bitmap.rows;++row) {
        const auto py=top+row;if (py<surface.y0 || py>=surface.y1 || py<0 || py>=surface.height) continue;
        const auto* source=bitmap.buffer+(bitmap.pitch>=0?row:bitmap.rows-1-row)*std::abs(bitmap.pitch);
        for (std::uint32_t col=0;col<bitmap.width;++col) {
            const auto px=left+col;if (px<surface.x0 || px>=surface.x1 || px<0 || px>=surface.width) continue;
            auto* pixel=reinterpret_cast<std::uint8_t*>(surface.buffer)+py*surface.pitch+px*surface.pixel_size;
            const auto alpha=source[col];
            for (std::int32_t component=0;component<surface.pixel_size;++component)
                pixel[component]=static_cast<std::uint8_t>(alpha+((255-alpha)*pixel[component]+127)/255);
        }
    }
    if (a[3]) std::memcpy(reinterpret_cast<void*>(a[3]),&metrics,sizeof(metrics));
    result=0;return true;
}
