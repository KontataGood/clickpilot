// Compile only with MSVC /Zs. No entry point or linked libraries.
#include <windows.h>
#include <cstddef>

static_assert(sizeof(void*) == 8 && sizeof(ULONG_PTR) == 8);
static_assert(sizeof(INPUT) == 40 && alignof(INPUT) == 8);
static_assert(offsetof(INPUT, type) == 0 && offsetof(INPUT, mi) == 8 && offsetof(INPUT, ki) == 8);
static_assert(sizeof(MOUSEINPUT) == 32 && alignof(MOUSEINPUT) == 8);
static_assert(offsetof(MOUSEINPUT, dx) == 0 && offsetof(MOUSEINPUT, dy) == 4);
static_assert(offsetof(MOUSEINPUT, mouseData) == 8 && offsetof(MOUSEINPUT, dwFlags) == 12);
static_assert(offsetof(MOUSEINPUT, time) == 16 && offsetof(MOUSEINPUT, dwExtraInfo) == 24);
static_assert(sizeof(KEYBDINPUT) == 24 && alignof(KEYBDINPUT) == 8);
static_assert(offsetof(KEYBDINPUT, wVk) == 0 && offsetof(KEYBDINPUT, wScan) == 2);
static_assert(offsetof(KEYBDINPUT, dwFlags) == 4 && offsetof(KEYBDINPUT, time) == 8);
static_assert(offsetof(KEYBDINPUT, dwExtraInfo) == 16);
static_assert(INPUT_MOUSE == 0 && INPUT_KEYBOARD == 1);
static_assert((MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK) == 0xC001);
static_assert(MOUSEEVENTF_LEFTDOWN == 2 && MOUSEEVENTF_LEFTUP == 4);
static_assert(MOUSEEVENTF_RIGHTDOWN == 8 && MOUSEEVENTF_RIGHTUP == 16);
static_assert(VK_LSHIFT == 0xA0 && VK_LCONTROL == 0xA2 && KEYEVENTF_KEYUP == 2);
