import argparse
from dataclasses import asdict

from festival_http import (ApiError, JSONHandler, SIDES, database, identifier, json_text,
                           read_peer, route, serve, write_transaction)
from proof.calibration import declaration_as_dict, parse_declaration
from proof.releases import decode_fixed_release
from screen.calibration import (enable_calibration, initialize_calibration_store,
                                read_current_calibration)
from screen.display import initialize_display_store, read_display
from screen.packages import initialize_package_store, load_fixed_package, read_install_confirmation
from screen.progression import perform_fixed_step
from screen.receipts import encode_receipt, initialize_receipts, read_first_receipt


def initialize_screen(path):
    with database(path) as db, write_transaction(db):
        initialize_package_store(db)
        initialize_display_store(db)
        initialize_receipts(db)
        initialize_calibration_store(db)


class ScreenHandler(JSONHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def read_phase(self, show_id):
        return read_peer(self.server.peers['console'], route('shows', show_id, 'phase'))

    def resolve_receipt(self, db, side, show_id, step_id):
        if side == self.server.side:
            receipt = read_first_receipt(db, show_id, step_id)
            return None if receipt is None else encode_receipt(receipt)
        return read_peer(self.server.peers[side], route('screens', side, 'fixed-steps', show_id, step_id))

    def install_package(self, db, side, body):
        show_id = identifier(body.get('show_id'), 'show_id')
        supplied = body.get('package')
        if not isinstance(supplied, dict):
            raise ApiError(400, 'invalid_package')
        original = read_peer(self.server.peers['console'], route('shows', show_id, 'package'))
        if original is None:
            raise ApiError(202, 'bound_package_unavailable', show_id=show_id)
        if json_text(original) != json_text(supplied):
            raise ApiError(409, 'bound_package_mismatch', show_id=show_id)
        return load_fixed_package(db, show_id, side, decode_fixed_release(original))

    def dispatch(self, method, path, body):
        if path[:2] != ('screens', self.server.side):
            raise ApiError(404, 'screen_route_not_found')
        side = self.server.side
        with database(self.server.db_path) as db:
            match method, path[2:]:
                case 'GET', ('calibration',):
                    declaration = read_current_calibration(db)
                    if declaration is None:
                        raise ApiError(404, 'calibration_not_enabled')
                    return 200, declaration_as_dict(declaration)
                case 'POST', ('calibration',):
                    declaration = enable_calibration(db, side, parse_declaration(body), self.read_phase)
                    return 200, declaration_as_dict(declaration)
                case 'GET', ('packages', show_id):
                    return 200, read_install_confirmation(db, show_id, side)
                case 'GET', ('display', show_id):
                    return 200, asdict(read_display(db, show_id))
                case 'GET', ('fixed-steps', show_id, step_id):
                    receipt = read_first_receipt(db, show_id, step_id)
                    if receipt is None:
                        raise ApiError(404, 'receipt_not_found', step_id=step_id)
                    return 200, encode_receipt(receipt)
                case 'POST', ('packages',):
                    return 200, self.install_package(db, side, body)
                case 'POST', ('fixed-steps',):
                    def read_receipt(previous_side, show_id, step_id):
                        return self.resolve_receipt(db, previous_side, show_id, step_id)

                    receipt = perform_fixed_step(
                        db, side, identifier(body.get('show_id'), 'show_id'),
                        identifier(body.get('step_id'), 'step_id'), body.get('previous_receipt'),
                        self.read_phase, read_receipt,
                    )
                    return 200, encode_receipt(receipt)
        raise ApiError(404, 'screen_route_not_found')


def main():
    parser = argparse.ArgumentParser(description='Run one film festival screen')
    parser.add_argument('--side', choices=SIDES, required=True)
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--console', required=True, help='Base URL of the console')
    parser.add_argument('--peer', required=True, help='Base URL of the other screen')
    args = parser.parse_args()
    other_side = 'right' if args.side == 'left' else 'left'
    initialize_screen(args.db)
    serve(args.port, ScreenHandler, args.db, {'console': args.console, other_side: args.peer}, args.side)


if __name__ == '__main__':
    main()
