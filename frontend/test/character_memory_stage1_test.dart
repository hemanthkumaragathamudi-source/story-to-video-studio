import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/character_refs_strip.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('Stage 1 Character Memory models', () {
    test('Character parses new profile and consistency fields', () {
      final char = Character.fromJson(<String, dynamic>{
        'id': 7,
        'project_id': 'demo',
        'name': 'Sora',
        'description': 'Lead mage',
        'facial_features': 'scar on left cheek',
        'eye_color': 'amber',
        'character_role': 'protagonist',
        'consistency_mode': 'custom',
        'consistency_instructions': 'Keep scar visible.',
        'created_at': '2026-12-30T00:00:00Z',
        'updated_at': '2026-12-30T01:00:00Z',
      });

      expect(char.facialFeatures, 'scar on left cheek');
      expect(char.eyeColor, 'amber');
      expect(char.characterRole, 'protagonist');
      expect(char.consistencyMode, 'custom');
      expect(char.consistencyInstructions, 'Keep scar visible.');
      expect(char.createdAt, '2026-12-30T00:00:00Z');
      expect(char.updatedAt, '2026-12-30T01:00:00Z');
      expect(char.traitSummary, contains('Role: protagonist'));
      expect(char.traitSummary, contains('Eyes: amber'));
      expect(char.traitSummary, contains('Consistency: custom'));
    });

    test('CharacterReferenceItem parses metadata and filename', () {
      final ref = CharacterReferenceItem.fromJson(<String, dynamic>{
        'id': 11,
        'project_id': 'demo',
        'character_id': 7,
        'image_path': 'storage/projects/demo/characters/char_7_abcd1234.png',
        'label': 'Front Face',
        'category': 'face',
        'description': 'Neutral lighting',
        'is_primary': true,
        'sort_order': 2,
        'mime_type': 'image/png',
        'width': 1280,
        'height': 720,
        'size_bytes': 4096,
      });

      expect(ref.category, 'face');
      expect(ref.description, 'Neutral lighting');
      expect(ref.isPrimary, isTrue);
      expect(ref.sortOrder, 2);
      expect(ref.mimeType, 'image/png');
      expect(ref.width, 1280);
      expect(ref.height, 720);
      expect(ref.sizeBytes, 4096);
      expect(ref.filename, 'char_7_abcd1234.png');
    });
  });

  testWidgets('CharacterRefsStrip renders thumbnails, badges, and controls',
      (WidgetTester tester) async {
    final mockClient = MockClient((http.Request request) async {
      if (request.method == 'GET' &&
          request.url.path.endsWith('/characters/7/references')) {
        return http.Response(
          jsonEncode(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 1,
              'project_id': 'demo',
              'character_id': 7,
              'image_path': 'storage/projects/demo/characters/char_7_a.png',
              'label': 'Face ref',
              'category': 'face',
              'is_primary': true,
              'sort_order': 0,
              'width': 1280,
              'height': 720,
            },
            <String, dynamic>{
              'id': 2,
              'project_id': 'demo',
              'character_id': 7,
              'image_path': 'storage/projects/demo/characters/char_7_b.png',
              'label': 'Outfit ref',
              'category': 'outfit',
              'is_primary': false,
              'sort_order': 1,
            },
          ]),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });

    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: CharacterRefsStrip(
              api: api,
              projectId: 'demo',
              characterId: 7,
              borderColor: Colors.grey,
              subtleColor: Colors.black12,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('REFERENCE GALLERY (2)'), findsOneWidget);
    expect(find.text('FACE'), findsOneWidget);
    expect(find.text('OUTFIT'), findsOneWidget);
    expect(find.text('1280x720'), findsOneWidget);
    expect(find.byTooltip('Move up'), findsNWidgets(2));
    expect(find.byTooltip('Move down'), findsNWidgets(2));
    expect(find.byTooltip('Set primary'), findsOneWidget);
    expect(find.byTooltip('Replace image'), findsNWidgets(2));
    expect(find.byTooltip('Delete reference'), findsNWidgets(2));
  });
}
