import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:frontend/models.dart';
import 'package:frontend/widgets/paste_story_editor.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('normalizeStoryFilename sanitizes Windows chars and enforces .txt/.md', () {
    expect(normalizeStoryFilename(''), 'story.txt');
    expect(normalizeStoryFilename('   '), 'story.txt');
    expect(normalizeStoryFilename('chapter1'), 'chapter1.txt');
    expect(normalizeStoryFilename('notes.md'), 'notes.md');
    expect(normalizeStoryFilename('EP:01/Draft*'), 'EP_01_Draft_.txt');
    expect(normalizeStoryFilename('...'), 'story.txt');
  });

  testWidgets(
      'PasteStoryEditor validates empty input, clears draft, and uploads UTF-8 multipart bytes at 800x600 without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(800, 600);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    var uploadCalls = 0;
    String? sentPath;
    String? sentBody;
    UploadResult? savedResult;
    String? errorMsg;

    final mockClient = MockClient.streaming((http.BaseRequest req, http.ByteStream bodyStream) async {
      uploadCalls += 1;
      sentPath = '${req.method} ${req.url.path}';
      final bytes = await bodyStream.toBytes();
      sentBody = utf8.decode(bytes, allowMalformed: true);
      final respJson = jsonEncode(<String, dynamic>{
        'project_id': 'demo',
        'filename': 'chapter_one_draft.txt',
        'saved_path': 'storage/projects/demo/chapter_one_draft.txt',
        'size_bytes': 42,
      });
      final respBytes = utf8.encode(respJson);
      return http.StreamedResponse(
        Stream<List<int>>.value(respBytes),
        200,
        headers: const <String, String>{'content-type': 'application/json'},
      );
    });

    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);
    final fnCtrl = TextEditingController(text: 'story.txt');
    final txtCtrl = TextEditingController();
    addTearDown(fnCtrl.dispose);
    addTearDown(txtCtrl.dispose);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: PasteStoryEditor(
              api: api,
              projectId: 'demo',
              filenameController: fnCtrl,
              textController: txtCtrl,
              isUploading: false,
              bgColor: Colors.white,
              surfaceColor: Colors.white,
              borderColor: Colors.grey,
              inkColor: Colors.black,
              secondaryColor: Colors.black54,
              mutedColor: Colors.grey,
              onUploadStarted: () {},
              onUploadSuccess: (res) => savedResult = res,
              onUploadError: (e) => errorMsg = e,
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Empty validation prevents network upload
    await tester.tap(find.text('Save as Story'));
    await tester.pumpAndSettle();
    expect(uploadCalls, 0);
    expect(find.text('Paste or write story text before saving.'), findsOneWidget);

    // Type text, verify live char count, clear it
    await tester.enterText(find.byType(TextField).last, 'Draft line');
    await tester.pumpAndSettle();
    expect(find.text('10 chars'), findsOneWidget);

    await tester.tap(find.text('Clear'));
    await tester.pumpAndSettle();
    expect(find.text('0 chars'), findsOneWidget);

    // Enter sanitized filename + UTF-8 text (with non-ASCII dash) and save
    await tester.enterText(find.byType(TextField).first, 'chapter_one:draft');
    await tester.enterText(find.byType(TextField).last, 'Hero: Ready — let\'s move.');
    await tester.pumpAndSettle();
    expect(find.text('25 chars'), findsOneWidget);

    await tester.tap(find.text('Save as Story'));
    await tester.pumpAndSettle();

    expect(errorMsg, isNull);
    expect(uploadCalls, 1);
    expect(sentPath, 'POST /projects/demo/upload');
    expect(fnCtrl.text, 'chapter_one_draft.txt');
    expect(sentBody, contains('filename="chapter_one_draft.txt"'));
    expect(sentBody, contains('Hero: Ready — let\'s move.'));
    expect(savedResult?.filename, 'chapter_one_draft.txt');
    expect(tester.takeException(), isNull);
  });
}
