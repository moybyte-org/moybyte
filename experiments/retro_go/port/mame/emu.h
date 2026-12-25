/* What MAME's z80.cpp takes from MAME, in front of it as port/SDL2/SDL.h is
 * in front of Retro-Go (port/moy_z80.cpp includes it all in a namespace):
 * its CPU device with no machine round it. Memory, ports and the interrupt's
 * vector are the includer's: bus_read, bus_write, port_read, port_write and
 * irq_vector, which it defines before this. The debugger, the log, the save
 * items and the state table are nothing. */
#define TRUE 1
#define FALSE 0
#define FUNC(f) &f
#define NAME(x) x

typedef UINT32 offs_t;
enum { STATE_GENPC, STATE_GENPCBASE, STATE_GENSP, STATE_GENFLAGS };
enum { ENDIANNESS_LITTLE };
enum address_spacenum { AS_PROGRAM, AS_IO, AS_DECRYPTED_OPCODES };

template <class... T> inline void logerror(T...) {}
template <class... T> inline void fatalerror(T...) {}

struct direct_read_data {
    static UINT8 read_byte(offs_t a) { return bus_read((UINT16)a); }
};
struct program_space : direct_read_data {
    static void write_byte(offs_t a, UINT8 v) { bus_write((UINT16)a, v); }
    direct_read_data &direct() { return *this; }
};
struct io_space {
    static UINT8 read_byte(offs_t a) { return port_read((UINT16)a); }
    static void write_byte(offs_t a, UINT8 v) { port_write((UINT16)a, v); }
};
/* The space a device asks its machine for: whichever its pointer is of. */
struct any_space {
    any_space operator&() const { return *this; }
    template <class T> operator T *() const { static T t; return &t; }
};

struct machine_config {};
struct device_t;
struct device_state_entry { int index() const { return 0; } };
struct address_space_config {
    address_space_config(const char *, int, int, int, int) {}
};
/* MAME's callback lines: nothing is on them here. */
struct devcb_line {
    template <class T> devcb_line(T &) {}
    void resolve_safe() {}
    template <class T> void operator()(T) {}
};

typedef void (*device_type)();
template <class T> void device_creator() {}

/* A row of the debugger's state table. */
struct state_row {
    state_row &noshow() { return *this; }
    state_row &formatstr(const char *) { return *this; }
    state_row &callimport() { return *this; }
    state_row &callexport() { return *this; }
    state_row &mask(int) { return *this; }
};
namespace std { struct string {}; }
template <class... T> std::string string_format(T...) { return std::string(); }
#define CPU_DISASSEMBLE(name) offs_t no_disassembler
#define CPU_DISASSEMBLE_NAME(name) disassemble_none
template <class... T> offs_t disassemble_none(T...) { return 0; }

struct cpu_device {
    template <class... T> cpu_device(T...) {}
    int *m_icountptr;

    static const char *tag() { return ""; }
    static const void *static_config() { return nullptr; }
    static bool has_space(address_spacenum) { return false; }
    static bool has_configured_map(address_spacenum) { return false; }
    static any_space space(address_spacenum) { return any_space(); }
    template <class... T> static void save_item(T...) {}
    template <class... T> static state_row state_add(T...) { return state_row(); }
    static int standard_irq_callback_member(cpu_device &, int) { return 0xff; }
};
/* The vector an interrupt reads off the bus. */
struct device_irq_acknowledge_delegate {
    template <class... T> device_irq_acknowledge_delegate(T...) {}
    int operator()(cpu_device &, int line) const { return irq_vector(line); }
};
