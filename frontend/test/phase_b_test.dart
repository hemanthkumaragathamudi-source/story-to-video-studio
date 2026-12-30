import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/api_client.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  test('characterReferenceThumbUrl appends /thumb and optional version', () {
    final api = StudioApiClient(baseUrl: 'http://127.0.0.1:8000');
    expect(
      api.characterReferenceThumbUrl('demo', 'char_1_abc.png'),
      'http://127.0.0.1:8000/projects/demo/characters/references/char_1_abc.png/thumb',
    );
    expect(
      api.characterReferenceThumbUrl('demo', 'char_1_abc.png', version: 3),
      'http://127.0.0.1:8000/projects/demo/characters/references/char_1_abc.png/thumb?v=3',
    );
  });

  test('getSplitImpact and splitStoryIntoScenes pass confirm_replace', () async {
    Map<String, dynamic>? capturedBody;
    final mockClient = MockClient((http.Request request) async {
      if (request.method == 'GET' &&
          request.url.path.endsWith('/split/impact')) {
        return http.Response(
          jsonEncode(<String, dynamic>{
            'project_id': 'demo',
            'scene_count': 4,
            'shot_count': 6,
            'assignment_count': 3,
            'rendered_clip_count': 2,
            'has_destructive_impact': true,
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      if (request.method == 'POST' && request.url.path.endsWith('/split')) {
        capturedBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode(<String, dynamic>{
            'project_id': 'demo',
            'filename': 'story.txt',
            'scene_count': 2,
            'scenes': <dynamic>[],
          }),
          200,
          headers: const <String, String>{'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });

    final api =
        StudioApiClient(baseUrl: 'http://127.0.0.1:8000', client: mockClient);
    final impact = await api.getSplitImpact('demo');
    expect(impact['has_destructive_impact'], isTrue);
    expect(impact['shot_count'], 6);
    expect(impact['assignment_count'], 3);

    await api.splitStoryIntoScenes(
      projectId: 'demo',
      filename: 'story.txt',
      confirmReplace: true,
    );
    expect(capturedBody?['confirm_replace'], isTrue);
    expect(capturedBody?['filename'], 'story.txt');
  });
}
