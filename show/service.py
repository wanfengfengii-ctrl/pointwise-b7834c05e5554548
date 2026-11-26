import argparse
from dataclasses import asdict

from catalog.drafts import save_draft_revision
from catalog.frames import FrameRepository, initialize_frames
from catalog.revisions import RevisionRepository, initialize_revisions
from festival_http import (ApiError, JSONHandler, PeerUnavailable, database, identifier,
                           read_peer, request_json, route, serve, write_transaction)
from proof.previews import preview_revision
from proof.releases import ReleaseRepository, encode_fixed_release, initialize_releases, issue_fixed_release
from report.archive import initialize_archive, read_report
from report.closing import close_show
from show.enrollment import initialize_enrollments, require_enrollment
from show.install import install_show
from show.lifecycle import open_show, read_show_phase


def initialize_console(path):
    with database(path) as db, write_transaction(db):
        initialize_frames(db)
        initialize_revisions(db)
        initialize_releases(db)
        initialize_enrollments(db)
        initialize_archive(db)


class ConsoleHandler(JSONHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def send_package(self, side, show_id, package):
        try:
            status, value = request_json(self.server.peers[side], route('screens', side, 'packages'),
                                         'POST', {'show_id': show_id, 'package': package})
        except PeerUnavailable:
            return None
        if status == 409:
            details = {key: item for key, item in value.items() if key != 'error'}
            raise ApiError(409, value.get('error', 'screen_package_conflict'), side=side, **details)
        return value if status == 200 else None

    def read_confirmation(self, side, show_id):
        try:
            status, value = request_json(
                self.server.peers[side], route('screens', side, 'packages', show_id))
        except PeerUnavailable:
            return None
        if status == 409:
            details = {key: item for key, item in value.items() if key != 'error'}
            raise ApiError(409, value.get('error', 'install_confirmation_mismatch'), side=side,
                           **details)
        return value if status == 200 else None

    def read_receipt(self, side, show_id, step_id):
        return read_peer(self.server.peers[side],
                         route('screens', side, 'fixed-steps', show_id, step_id))

    def dispatch(self, method, path, body):
        with database(self.server.db_path) as db:
            if method == 'GET':
                return 200, self.get_resource(db, path)
            return self.post_resource(db, path, body)

    def get_resource(self, db, path):
        revisions = RevisionRepository(db)
        match path:
            case ('frames', frame_id):
                return asdict(FrameRepository(db).get(frame_id))
            case ('drafts', revision_id):
                return asdict(revisions.get(revision_id))
            case ('previews', revision_id):
                return asdict(preview_revision(revisions.get(revision_id)))
            case ('releases', release_id):
                return encode_fixed_release(ReleaseRepository(db).get(release_id))
            case ('shows', show_id, 'phase'):
                return asdict(read_show_phase(db, show_id))
            case ('shows', show_id, 'package'):
                enrollment = require_enrollment(db, show_id)
                return encode_fixed_release(ReleaseRepository(db).get(enrollment.release_id))
            case ('shows', show_id, 'report'):
                report = read_report(db, show_id)
                if report is None:
                    raise ApiError(404, 'report_not_found', show_id=show_id)
                return asdict(report)
        raise ApiError(404, 'route_not_found')

    def post_resource(self, db, path, body):
        match path:
            case ('frames',):
                with write_transaction(db):
                    return 200, asdict(FrameRepository(db).register(body))
            case ('drafts',):
                with write_transaction(db):
                    revision = save_draft_revision(FrameRepository(db), RevisionRepository(db), body)
                    return 200, asdict(revision)
            case ('releases',):
                with write_transaction(db):
                    release = issue_fixed_release(RevisionRepository(db), ReleaseRepository(db), body)
                    return 200, encode_fixed_release(release)
            case ('shows', show_id, 'install'):
                release_id = identifier(body.get('release_id'), 'release_id')
                return install_show(db, identifier(show_id, 'show_id'), release_id, self.send_package)
            case ('shows', show_id, 'open'):
                return 200, asdict(open_show(db, show_id, self.read_confirmation))
            case ('shows', show_id, 'close'):
                return 200, asdict(close_show(db, show_id, self.read_receipt))
        raise ApiError(404, 'route_not_found')


def main():
    parser = argparse.ArgumentParser(description='Run the film festival console')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--left', required=True, help='Base URL of the left screen')
    parser.add_argument('--right', required=True, help='Base URL of the right screen')
    args = parser.parse_args()
    initialize_console(args.db)
    serve(args.port, ConsoleHandler, args.db, {'left': args.left, 'right': args.right})


if __name__ == '__main__':
    main()
