import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/character_outfits_section.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('CharacterOutfit parses fields and CharacterReferenceItem parses outfit_id', () {
    final outfit = CharacterOutfit.fromJson(<String, dynamic>{
      'id': 3,
      'project_id': 'demo',
      'character_id': 7,
      'name': 'Battle Armor',
      'description': 'Black cloak with silver clasp',
      'is_default': true,
      'sort_order': 1,
    });
    expect(outfit.id, 3);
    expect(outfit.name, 'Battle Armor');
    expect(outfit.description, 'Black cloak with silver clasp');
    expect(outfit.isDefault, isTrue);
    expect(outfit.sortOrder, 1);

    final ref = CharacterReferenceItem.fromJson(<String, dynamic>{
      'id': 9,
      'project_id': 'demo',
      'character_id': 7,
      'image_path': 'storage/projects/demo/characters/char_7_ref.png',
      'outfit_id': 3,
    });
    expect(ref.outfitId, 3);
  });

  testWidgets('CharacterOutfitsSection displays outfits and controls',
      (WidgetTester tester) async {
    final mockClient = MockClient((http.Request request) async {
      if (request.method == 'GET' &&
          request.url.path.endsWith('/characters/7/outfits')) {
        return http.Response(
          jsonEncode(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 1,
              'project_id': 'demo',
              'character_id': 7,
              'name': 'Casual',
              'description': 'White hoodie',
              'is_default': true,
              'sort_order': 0,
            },
            <String, dynamic>{
              'id': 2,
              'project_id': 'demo',
              'character_id': 7,
              'name': 'Battle Armor',
              'description': 'Dark cloak',
              'is_default': false,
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
            child: CharacterOutfitsSection(
              api: api,
              projectId: 'demo',
              characterId: 7,
              surfaceColor: Colors.white,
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

    expect(find.text('OUTFITS (2)'), findsOneWidget);
    expect(find.text('Casual'), findsOneWidget);
    expect(find.text('Battle Armor'), findsOneWidget);
    expect(find.text('DEFAULT'), findsOneWidget);
    expect(find.text('Add Outfit'), findsOneWidget);
    expect(find.byTooltip('Set as default'), findsOneWidget);
    expect(find.byTooltip('Edit outfit'), findsNWidgets(2));
    expect(find.byTooltip('Delete outfit'), findsNWidgets(2));
  });
}
