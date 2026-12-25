import 'package:flutter/material.dart';

import 'dashboard_page.dart';

void main() {
  runApp(const StoryToVideoApp());
}

class StoryToVideoApp extends StatelessWidget {
  const StoryToVideoApp({super.key});

  @override
  Widget build(BuildContext context) {
    const black = Color(0xFF0A0A0A);
    const white = Color(0xFFFFFFFF);
    const grayBorder = Color(0xFFD9D9D9);
    const grayBg = Color(0xFFF7F7F7);

    return MaterialApp(
      title: 'Story to Video Studio',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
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
      ),
      home: const DashboardPage(),
    );
  }
}
