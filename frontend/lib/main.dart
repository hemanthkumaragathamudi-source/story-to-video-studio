import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'dashboard_page.dart';

const String _kThemeStorageKey = 'studio_theme_mode';

void main() {
  runApp(const StoryToVideoApp());
}

class StoryToVideoApp extends StatefulWidget {
  const StoryToVideoApp({super.key});

  @override
  State<StoryToVideoApp> createState() => _StoryToVideoAppState();
}

class _StoryToVideoAppState extends State<StoryToVideoApp> {
  final FlutterSecureStorage _prefsStorage = const FlutterSecureStorage();
  ThemeMode _themeMode = ThemeMode.dark;

  @override
  void initState() {
    super.initState();
    _loadThemeMode();
  }

  Future<void> _loadThemeMode() async {
    try {
      final saved = await _prefsStorage.read(key: _kThemeStorageKey);
      if (!mounted || saved == null) {
        return;
      }
      setState(() {
        _themeMode = saved == 'light' ? ThemeMode.light : ThemeMode.dark;
      });
    } catch (_) {
      // Fall back to default dark monochrome theme if storage is unavailable.
    }
  }

  Future<void> _setThemeMode(ThemeMode mode) async {
    setState(() {
      _themeMode = mode;
    });
    try {
      await _prefsStorage.write(
        key: _kThemeStorageKey,
        value: mode == ThemeMode.light ? 'light' : 'dark',
      );
    } catch (_) {
      // Theme still applies immediately in memory if storage write fails.
    }
  }

  ThemeData _buildLightTheme() {
    const black = Color(0xFF0A0A0A);
    const white = Color(0xFFFFFFFF);
    const grayBorder = Color(0xFFD9D9D9);
    const grayBg = Color(0xFFF7F7F7);

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      scaffoldBackgroundColor: grayBg,
      colorScheme: const ColorScheme.light(
        primary: black,
        onPrimary: white,
        secondary: Color(0xFF404040),
        onSecondary: white,
        surface: white,
        onSurface: black,
        outline: grayBorder,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: white,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 12,
          vertical: 12,
        ),
        labelStyle: const TextStyle(fontSize: 13, color: Color(0xFF595959)),
        hintStyle: const TextStyle(fontSize: 13, color: Color(0xFF9E9E9E)),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: grayBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: grayBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: black, width: 1.4),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: black, width: 1.2),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: black, width: 1.4),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: black,
          foregroundColor: white,
          disabledBackgroundColor: const Color(0xFFE0E0E0),
          disabledForegroundColor: const Color(0xFF8C8C8C),
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(4),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: black,
          disabledForegroundColor: const Color(0xFF9E9E9E),
          side: const BorderSide(color: grayBorder),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(4),
          ),
        ),
      ),
    );
  }

  ThemeData _buildDarkTheme() {
    const bg = Color(0xFF0A0A0A);
    const surface = Color(0xFF141414);
    const border = Color(0xFF2B2B2B);
    const white = Color(0xFFF5F5F5);

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: bg,
      colorScheme: const ColorScheme.dark(
        primary: white,
        onPrimary: bg,
        secondary: Color(0xFFB5B5B5),
        onSecondary: bg,
        surface: surface,
        onSurface: white,
        outline: border,
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: surface,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 12,
          vertical: 12,
        ),
        labelStyle: const TextStyle(fontSize: 13, color: Color(0xFFB5B5B5)),
        hintStyle: const TextStyle(fontSize: 13, color: Color(0xFF6E6E6E)),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: white, width: 1.4),
        ),
        errorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: white, width: 1.2),
        ),
        focusedErrorBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(4),
          borderSide: const BorderSide(color: white, width: 1.4),
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: white,
          foregroundColor: bg,
          disabledBackgroundColor: const Color(0xFF262626),
          disabledForegroundColor: const Color(0xFF666666),
          elevation: 0,
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(4),
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: white,
          disabledForegroundColor: const Color(0xFF666666),
          side: const BorderSide(color: border),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
          textStyle: const TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(4),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Story to Video Studio',
      debugShowCheckedModeBanner: false,
      theme: _buildLightTheme(),
      darkTheme: _buildDarkTheme(),
      themeMode: _themeMode,
      home: DashboardPage(
        themeMode: _themeMode,
        onThemeModeChanged: _setThemeMode,
      ),
    );
  }
}
