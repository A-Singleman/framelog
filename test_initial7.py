"""RC7 regression matrix. Synthetic evidence is produced in memory."""
import unittest
from copy import deepcopy
from itertools import permutations
from test_publication7 import portrait
from test_audit import issue,subsequent
from workspace import fact_digest,can_verify
from outcomes import apply,decision,resolve,propose,revert_scope,check_scope


def case(*rows):
    return portrait(*[(v,o,'fixed','current') for v,o in rows])[1]


def refresh(d):
    for e in d['evidence'][1:]:e['facts']=fact_digest(d,e)
    return apply(d)


class InitialCoverage(unittest.TestCase):
    def test_earlier_pass_plus_other_direction_never_close(self):
        for pair in permutations(((41,'portrait'),(43,'landscape'))):
            d=case(*pair)
            self.assertEqual(d['status'],'Pending')
            self.assertEqual(resolve(d).missing,('portrait',))
            self.assertEqual(resolve(d).target['version'],'1.0 (43)')
            self.assertFalse(can_verify(d))

    def test_passing_required_condition_on_correct_build(self):
        for seq in permutations(((41,'portrait'),(43,'landscape'),(43,'portrait'))):
            self.assertTrue(can_verify(case(*seq)))

    def test_earlier_failure_then_pass_still_does_not_cover_initial(self):
        d=portrait((40,'portrait','persists','current'),(41,'portrait','fixed','current'))[1]
        self.assertEqual(d['status'],'Pending')
        self.assertIsNone(resolve(d).target)
        self.assertEqual(resolve(d).gap,'older')

    def test_coverage_not_carried_to_later_target(self):
        self.assertFalse(can_verify(case((43,'portrait'),(44,'landscape'))))
        self.assertTrue(can_verify(case((43,'portrait'),(44,'landscape'),(44,'portrait'))))

    def test_second_direction_must_be_covered_on_current_target(self):
        for k in ('basis','conditions','expected','steps'):
            for phrase in ('横屏及竖屏','Both orientations','Portrait and landscape'):
                d=case((43,'landscape'),(44,'portrait'))
                d[k]=phrase
                self.assertEqual(refresh(d).missing,('landscape',))
                self.assertFalse(can_verify(d))

    def test_history_never_supplies_target_or_coverage(self):
        for result in ('fixed','persists','uncertain','cannot_reproduce'):
            row=(43,'portrait',result,'history')
            a=portrait(row)[1]
            self.assertEqual(a['status'],'Pending')
            self.assertIsNone(resolve(a).target)
            self.assertIsNone(a['target_uid'])
            self.assertFalse(can_verify(portrait(row,(43,'landscape','fixed','current'))[1]))

    def test_unknown_or_unordered_build(self):
        for key,value in (('build',''),('build','42'),('build','bad'),('version_name','preview')):
            d=case((43,'portrait'))
            d['evidence'][1]['android'][key]=value
            self.assertNotEqual(refresh(d).status,'Verified')

    def test_source_and_device(self):
        for key in ('device','package','android','kind'):
            d=case((43,'portrait'))
            d['evidence'][1]['android'][key]='another'
            self.assertNotEqual(refresh(d).status,'Verified')

    def test_evidence_time_not_signature(self):
        d=case((43,'portrait'))
        e=d['evidence'][1]
        e['captured_at']='2026-12-22T01:00:00+08:00'
        e['time']='2030-01-01T01:00:00+08:00'
        self.assertEqual(refresh(d).gap,'time')

    def test_known_contradictions(self):
        for before,after in [('Portrait','Landscape'),('Wi-Fi','No WiFi'),('Wi-Fi required','无 Wi-Fi'),
               ('WiFi on','Wi-Fi off'),('signed in','not signed in'),('airplane mode: on','airplane mode: off'),
               ('dark mode','dark mode off'),('离线','非离线状态'),('keyboard','mouse'),
               ('飞行模式开启','飞行模式关闭'),('Offline','Online')]:
            d=case((43,'portrait'))
            d['conditions']=before
            d['evidence'][1]['conditions']=after
            self.assertEqual(refresh(d).status,'Pending',(before,after))

    def test_key_values_are_not_truncated_or_replaced(self):
        for a,b in [('role="guest"','role="manager"'),('timezone=Europe/London','timezone=Europe/Paris'),
                ('角色＝访客','角色＝管理员'),('region="North America"','region="North Africa"'),
                ('app.role=guest','team.role=guest'),('role=guest','role=guest;role=admin'),
                ('browser=Chrome@120','browser=Chrome@119'),('user=a@b.invalid','user=a@c.invalid')]:
            for field in ('basis','conditions','steps'):
                d=case((43,'portrait'))
                d[field]=a
                d['evidence'][1][field]=b
                self.assertEqual(refresh(d).status,'Pending',(field,a,b))

    def test_positive_rewording(self):
        for a,b in [('Portrait','In portrait mode'),('Offline','No network, portrait'),
                    ('role="Guest", mode=Offline','mode=OFFLINE. role=guest. Portrait'),
                    ('Wi-Fi','wifi'),('竖屏','Portrait')]:
            d=case((43,'portrait'))
            d['conditions']=a
            d['evidence'][1]['conditions']=b
            self.assertEqual(refresh(d).status,'Verified',(a,b))

    def test_manual_numerical_order_and_branches(self):
        for build,passable in [('1.9',False),('1.11',True),('1.100',True),('v1.10',False),
                               ('beta-45',False),('unknown',False),('1.10.1-rc',False)]:
            d=issue()
            d['version']=d['evidence'][0]['version']='1.10'
            d['revision']=1
            d['evidence'].append(dict(subsequent(version=build,verdict='fixed'),intent='current'))
            self.assertEqual(refresh(d).status=='Verified',passable,build)

    def test_ordinary_scope_is_not_initial_override(self):
        for row in ((41,'portrait'),(43,'landscape')):
            d=case(row)
            uid=d['evidence'][1]['uid']
            ordinary=propose(d,uid,[uid],'Review','A')
            self.assertFalse(can_verify(ordinary))
            limited=propose(d,uid,[uid],'Trial confined to this configuration','B',override_initial=True)
            self.assertTrue(can_verify(limited))
            self.assertEqual(limited['evidence'],d['evidence'])
            check_scope(d,limited)
            restored=revert_scope(limited,'Original release requirements apply','C')
            self.assertFalse(can_verify(restored))
            self.assertIsNone(resolve(restored).scope)
            self.assertEqual(restored['scope_history'][0],limited['scope_history'][0])
            self.assertTrue(restored['scope_history'][1]['previous_override'])
            check_scope(limited,restored)

    def test_tampered_or_unnecessary_override(self):
        d=case((43,'portrait'))
        uid=d['evidence'][1]['uid']
        with self.assertRaises(ValueError):propose(d,uid,[uid],'Trial only','B',override_initial=True)
        d=case((43,'landscape'))
        uid=d['evidence'][1]['uid']
        a=propose(d,uid,[uid],'Trial only','B',override_initial=True)
        for field,value in [('initial_uid','not-original'),('initial_gap',''),('previous_status','Verified')]:
            b=deepcopy(a)
            b['scope_history'][0][field]=value
            with self.assertRaises(ValueError):check_scope(d,b)

    def test_new_failure_blocks_scope(self):
        d=case((43,'landscape'))
        uid=d['evidence'][1]['uid']
        a=propose(d,uid,[uid],'Trial only','B',override_initial=True)
        e=portrait((44,'landscape','persists','current'))[1]['evidence'][-1]
        a['evidence'].append(e)
        self.assertEqual(refresh(a).status,'Reopened')
