"""Android recovery cannot be suspended while owning host allocator/ART locks."""
from pathlib import Path
import unittest
from tests.test_vulkan_driver_import_contract import braced_block

ROOT=Path(__file__).resolve().parents[1]
SOURCE=(ROOT/'funnel-arm/src/core/signals.cpp').read_text(encoding='utf-8')

class PauseHostLockContract(unittest.TestCase):
    def test_only_async_pause_is_masked_during_host_recovery(self):
        mask=braced_block(SOURCE,'static void FillHostRecoverySignalMask(')
        self.assertIn('#ifdef __ANDROID__',mask)
        self.assertIn('sigemptyset(mask)',mask)
        self.assertIn('sigaddset(mask, SIGSLEEP)',mask)
        for fault in ('SIGSEGV','SIGBUS','SIGILL','SIGFPE'):
            self.assertNotIn('sigaddset(mask, '+fault+')',mask)

    def test_all_android_handler_install_routes_use_the_mask(self):
        for signature in ('static void ReassertBusHandlerOnce(',
                          'extern "C" void executor_lsx4_install_jit_signal_handlers(',
                          'SignalDispatch::SignalDispatch('):
            self.assertIn('FillHostRecoverySignalMask(&action.sa_mask)',braced_block(SOURCE,signature))

    def test_fex_transaction_retains_nested_faults_and_async_wake(self):
        mask=braced_block(SOURCE,'static void FillFexSynchronousSignalMask(')
        self.assertIn('FillHostRecoverySignalMask(mask)',mask)
        self.assertIn('sigaddset(mask, SIGURG)',mask)
        prepare=braced_block(SOURCE,'static int PrepareFexSignalHandlers() {')
        self.assertIn('SA_SIGINFO | SA_ONSTACK | SA_NODEFER',prepare)
        self.assertIn('FillFexSynchronousSignalMask(&action.sa_mask)',prepare)
        verified=braced_block(SOURCE,'static bool IsPreparedFexAction(')
        self.assertIn('sigismember(&action.sa_mask, SIGSLEEP) == 1',verified)

    def test_resume_epoch_and_pause_delivery_are_not_disabled(self):
        self.assertIn('sigwait(&sigset, &sig)',SOURCE)
        self.assertIn('g_sleep_pause_active.load(std::memory_order_acquire)',SOURCE)
        self.assertIn('g_sleep_parked.fetch_sub(1',SOURCE)
        self.assertNotIn('CUSA07010',SOURCE)

if __name__=='__main__':unittest.main()
