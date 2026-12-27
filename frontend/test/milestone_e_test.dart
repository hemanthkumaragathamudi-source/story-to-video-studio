import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/audio_studio_panel.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Milestone E models & constants', () {
    test('Character parses voice rate, pitch, language, provider', () {
      final c = Character.fromJson(<String, dynamic>{
        'id': 1,
        'project_id': 'demo',
        'name': 'Kira',
        'description': 'Lead',
        'voice_preset': 'en-US-AvaNeural',
        'voice_rate': '+10%',
        'voice_pitch': '-5Hz',
        'voice_language': 'en-US',
        'voice_provider': 'edge_tts',
      });
      expect(c.voiceRate, '+10%');
      expect(c.voicePitch, '-5Hz');
      expect(c.voiceProvider, 'edge_tts');
    });

    test('StudioProject, SfxEvent, AudioLicenseRecord, ExportInfo parse E fields', () {
      final project = StudioProject.fromJson(<String, dynamic>{
        'project_id': 'demo',
        'title': 'Demo',
        'music_volume': 0.25,
        'music_start_sec': 1.5,
        'music_end_sec': 18.0,
        'music_fade_in_sec': 0.8,
        'music_fade_out_sec': 1.2,
        'music_loop': 0,
        'music_ducking_enabled': 1,
        'music_duck_amount': 0.75,
      });
      expect(project.musicVolume, 0.25);
      expect(project.musicLoop, isFalse);
      expect(project.musicDuckingEnabled, isTrue);
      expect(project.musicDuckAmount, 0.75);

      final sfx = SfxEvent.fromJson(<String, dynamic>{
        'id': 2,
        'project_id': 'demo',
        'scene_number': 1,
        'file_path': 'storage/projects/demo/sfx/sfx_a.wav',
        'category': 'rain',
        'start_seconds': 1.5,
        'volume': 0.5,
      });
      expect(sfx.category, 'rain');
      expect(sfx.filename, 'sfx_a.wav');

      final lic = AudioLicenseRecord.fromJson(<String, dynamic>{
        'id': 3,
        'project_id': 'demo',
        'media_role': 'music',
        'original_filename': 'theme.mp3',
        'creator': 'Artist',
        'license_type': 'CC-BY-4.0',
      });
      expect(lic.licenseType, 'CC-BY-4.0');

      final exp = ExportInfo.fromJson(<String, dynamic>{
        'status': 'assembled',
        'assembled': true,
        'scenes_included': 1,
        'size_bytes': 1234,
        'message': 'ok',
        'music_mixed': false,
        'music_warning': 'Music file missing',
      });
      expect(exp.musicWarning, 'Music file missing');
    });
  });

  testWidgets('AudioStudioPanel expands and shows controls', (tester) async {
    final client = MockClient((req) async {
      if (req.url.path.endsWith('/sfx') || req.url.path.endsWith('/licenses')) {
        return http.Response(jsonEncode(<dynamic>[]), 200);
      }
      return http.Response(jsonEncode(<String, dynamic>{}), 200);
    });
    final api = StudioApiClient(client: client);
    final project = StudioProject(
      id: 'demo',
      title: 'Demo',
      createdAt: DateTime(2026),
    );

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: AudioStudioPanel(
              api: api,
              project: project,
              surfaceColor: Colors.black,
              subtleColor: Colors.grey.shade900,
              borderColor: Colors.grey.shade700,
              inkColor: Colors.white,
              secondaryColor: Colors.grey.shade300,
              mutedColor: Colors.grey.shade500,
              onProjectUpdated: (_) {},
            ),
          ),
        ),
      ),
    );

    await tester.tap(find.text('AUDIO STUDIO — MUSIC, DUCKING, SFX & CREDITS'));
    await tester.pumpAndSettle();

    expect(find.text('Auto-Duck Under Dialogue'), findsOneWidget);
    expect(find.text('Loop Music'), findsOneWidget);
    expect(find.text('Add SFX'), findsOneWidget);
    expect(find.text('Add License'), findsOneWidget);
  });
}
